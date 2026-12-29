"""OpenClaw is taken out of the conversation core and served by the add-on's hooks.

Fails without the change: the core conversation files name OpenClaw, the
compatibility module sits under app/talk/gateways, the session-reset route is
on the core conversation blueprint, and the add-on registers no conversation
hooks or instructions folder.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from flask import Flask

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.append(str(REPO))

CORE_FILES = [
    "app/talk/conversation.py",
    "app/talk/instructions.py",
    "app/talk/vision.py",
    "app/talk/interim_status.py",
    "app/talk/gateways/__init__.py",
    "app/talk/gateways/base.py",
    "app/talk/prompts/voice-system-prompt.md",
]


def _empty_registry(monkeypatch):
    from app.plugins import plugins as registry
    monkeypatch.setattr(registry, "_hooks", {})
    monkeypatch.setattr(registry, "_hook_providers", {})
    monkeypatch.setattr(registry, "_hook_provider_keys", {})
    monkeypatch.setattr(registry, "_hook_provider_owners", {})
    monkeypatch.setattr(registry, "_current_plugin_id", None)
    monkeypatch.setattr(registry, "_hooks_bootstrapped", True)
    return registry


def test_core_conversation_files_do_not_name_openclaw():
    offenders = []
    for rel in CORE_FILES:
        src = (REPO / rel).read_text(encoding="utf-8")
        low = src.lower()
        for word in ("openclaw", "clawdbot"):
            if word in low:
                offenders.append(f"{rel}: {word}")
        if rel.endswith(".py") and "gateways.compat" in src:
            offenders.append(f"{rel}: gateways.compat")
    assert not offenders, offenders


def test_compat_lives_in_the_openclaw_addon():
    assert (REPO / "plugins" / "openclaw" / "compat.py").is_file()
    assert not (REPO / "app" / "talk" / "gateways" / "compat.py").exists()
    from plugins.openclaw.compat import is_subagent_session_key, is_system_response
    assert is_system_response("NO_REPLY") is True
    assert is_system_response("hello") is False
    assert is_subagent_session_key("agent:main:subagent:abc123") is True
    assert is_subagent_session_key("agent:main:main") is False


def test_openclaw_addon_registers_conversation_hooks(monkeypatch):
    registry = _empty_registry(monkeypatch)
    from plugins.openclaw.register import register_openclaw_hooks
    register_openclaw_hooks()

    system_response = registry.get_hook("system_response")
    assert callable(system_response)
    assert system_response("NO_REPLY") is True
    assert system_response("a normal answer") is False

    subagent_key = registry.get_hook("subagent_session_key")
    assert callable(subagent_key)
    assert subagent_key("agent:main:subagent:abc123") is True
    assert subagent_key("agent:main:main") is False

    hints = registry.get_hook("conversation_gateway_hints")
    assert callable(hints)
    assert hints("voice_canvas_tool", "") == (
        "NEVER use the openclaw 'canvas' tool with action:'present' — "
        "it fails with 'node required'. ")
    assert hints("image_upload", "pic.png") == (
        "; OpenClaw path /home/node/.openclaw/workspace/uploads/pic.png if the "
        "image tool is ever needed — it rejects /app/runtime/uploads/.")
    assert hints("image_saved", "pic.png") == (
        " (OpenClaw: /home/node/.openclaw/workspace/uploads/pic.png; "
        "Hermes: /workspace/uploads/pic.png)")
    assert hints("canvas_style", "") == (
        " (OpenClaw: /app/runtime/canvas-pages/canvas-styles/ACTIVE-STYLE.md; "
        "Hermes: /workspace/canvas-pages/canvas-styles/ACTIVE-STYLE.md)")
    assert hints("restart_flag", "") == "/app/runtime/uploads/.restart-openclaw.flag"
    assert hints("unknown-kind", "") == ""

    providers = registry.get_hook_providers("instructions_folders")
    openclaw = [p for p in providers if p.get("scope") == "openclaw"]
    assert len(openclaw) == 1
    provider = openclaw[0]
    assert provider.get("gateway_id") == "openclaw"
    assert Path(provider["folder"]).name == "workspace"
    files = provider["files"]
    assert set(files) == {
        "soul", "identity", "agent", "client", "agents",
        "user", "tools", "memory", "claude", "heartbeat",
    }
    assert files["soul"]["path"] == "SOUL.md"
    assert files["soul"]["label"] == "Soul (Core Identity)"
    assert files["heartbeat"]["path"] == "HEARTBEAT.md"
    assert all(meta["hot_reload"] is False for meta in files.values())


def test_core_is_safe_and_quiet_without_the_addon(monkeypatch):
    _empty_registry(monkeypatch)
    import app.talk.conversation as conv
    import app.talk.interim_status as interim

    assert conv._is_system_response("NO_REPLY") is False
    assert conv._gateway_hint("image_upload", "pic.png") == ""
    assert conv._gateway_hint("voice_canvas_tool") == ""
    assert isinstance(conv._VOICE_INSTRUCTIONS, str)
    assert interim._is_subagent_session_key("agent:main:subagent:abc123") is False


def test_instructions_use_the_provider_and_core_only_without_it(monkeypatch):
    registry = _empty_registry(monkeypatch)
    import app.talk.instructions as inst

    assert set(inst._all_files()) == {"voice-system-prompt"}

    from plugins.openclaw.register import register_openclaw_hooks
    register_openclaw_hooks()

    files = inst._all_files()
    assert "voice-system-prompt" in files
    assert files["voice-system-prompt"]["scope"] == "app"
    assert files["soul"]["scope"] == "openclaw"
    assert Path(files["soul"]["path"]).name == "SOUL.md"
    assert files["soul"]["label"] == "Soul (Core Identity)"
    assert files["soul"]["description"] == (
        "Defines the agent's core identity, personality, and values.")
    assert files["soul"]["hot_reload"] is False

    class _Gw:
        def is_configured(self):
            return True

    class _Manager:
        def __init__(self, gateways):
            self.gateways = gateways

        def get(self, gateway_id):
            return self.gateways.get(gateway_id)

    manager = _Manager({"openclaw": _Gw()})
    assert inst._framework_of(manager, files["soul"]) == {
        "framework": "openclaw", "framework_installed": True}
    assert inst._framework_of(manager, files["voice-system-prompt"]) == {}
    # The core asks the manager for the provider's gateway id, not a fixed name.
    other_meta = {"scope": "other-framework", "_gateway_id": "other-gw"}
    other_manager = _Manager({"other-gw": _Gw()})
    assert inst._framework_of(other_manager, other_meta) == {
        "framework": "other-framework", "framework_installed": True}
    assert inst._framework_of(_Manager({}), other_meta) == {
        "framework": "other-framework", "framework_installed": False}


def test_deep_session_reset_route_lives_in_the_addon():
    from app.talk.conversation import conversation_bp
    core_app = Flask("core-conversation-only")
    core_app.register_blueprint(conversation_bp)
    assert "/api/session/reset-openclaw" not in {
        rule.rule for rule in core_app.url_map.iter_rules()}

    from plugins.openclaw.session_reset import bind_session_reset
    addon_app = Flask("addon-session-reset")
    bind_session_reset(addon_app)
    bind_session_reset(addon_app)
    rules = [rule for rule in addon_app.url_map.iter_rules()
             if rule.rule == "/api/session/reset-openclaw"]
    assert len(rules) == 1
    assert rules[0].endpoint == "conversation.session_reset"
    assert "POST" in rules[0].methods


def test_vision_container_helper_is_gone():
    from app.talk import vision
    assert not hasattr(vision, "_call_vision_via_claude")


def test_openclaw_page_bind_installs_the_session_reset_route():
    from plugins.openclaw.register import _bind_openclaw_pages
    app = Flask("addon-pages")
    _bind_openclaw_pages(app)
    assert "/api/session/reset-openclaw" in {
        rule.rule for rule in app.url_map.iter_rules()}


def test_app_answers_spoken_and_typed_turn_without_the_addon(tmp_path):
    bundled = tmp_path / "bundled-plugins"
    bundled.mkdir()
    for entry in (REPO / "plugins").iterdir():
        if entry.is_dir() and not entry.name.startswith(".") and entry.name != "openclaw":
            shutil.copytree(
                entry, bundled / entry.name,
                ignore=shutil.ignore_patterns("__pycache__"))
    user_plugins = tmp_path / "user-plugins"
    user_plugins.mkdir()
    canvas = tmp_path / "canvas-pages"
    canvas.mkdir()
    env = dict(os.environ)
    for key in (
        "AGENT_GATEWAY", "CANVAS_REQUIRE_AUTH", "CLAWDBOT_AUTH_TOKEN",
        "CLAWDBOT_GATEWAY_URL", "CLAWDBOT_MEMORY_DB", "CLAWDBOT_SESSIONS_DIR",
        "OPENCLAW_GATEWAY", "OPENCLAW_GATEWAY_URL",
    ):
        env.pop(key, None)
    env.update({
        "BUNDLED_PLUGIN_DIR": str(bundled),
        "PLUGIN_DIR": str(user_plugins),
        "AGENT_GATEWAY": "tmux-agent",
        "OVUI_DB_PATH": str(tmp_path / "usage.db"),
        "CANVAS_PAGES_DIR": str(canvas),
        "WORKSPACE_DIR": str(tmp_path / "workspace"),
        "PYTHONPATH": str(REPO),
        "PYTHONDONTWRITEBYTECODE": "1",
        "RATELIMIT_ENABLED": "false",
    })
    script = r'''
import json, os, sys
import app.main as server
import app.talk.conversation as conv
from app.plugins.plugins import get_hook
captured = []


class _ScriptedGateway:
    def is_configured(self):
        return True

    def get(self, gateway_id=None):
        return None

    def stream_to_queue(self, event_queue, message, session_key, captured_actions=None, **kw):
        captured.append(message)
        event_queue.put({"type": "handshake", "ms": 1})
        event_queue.put({"type": "text_done", "response": "ok", "actions": []})


conv.gateway_manager = _ScriptedGateway()
conv._connector_instructions = lambda: ""
conv._tts_generate_b64 = lambda text, **kw: "QUJD"
conv.save_conversation_turn = lambda **kw: None
conv.log_conversation = lambda *a, **kw: None
conv.log_metrics = lambda m: None
conv._start_stream_offline_relay = lambda **kw: None
client = server.app.test_client(use_cookies=False)
out = {}
for name, payload in (
    ("spoken", {"message": "hello spoken", "session_id": "no-addon-spoken",
                "tts_provider": "groq"}),
    ("typed", {"message": "hello typed", "session_id": "no-addon-typed",
               "skip_tts": True}),
):
    answer = client.post("/api/conversation?stream=1", json=payload)
    body = answer.get_data(as_text=True)
    status = answer.status_code
    answer.close()
    out[name] = {"status": status, "done": '"text_done"' in body,
                 "response_ok": '"response": "ok"' in body}
out["gateway_calls"] = len(captured)
out["system_response_hook"] = get_hook("system_response") is not None
print("RESULT_JSON=" + json.dumps(out), flush=True)
os._exit(0)
'''
    proc = subprocess.run(
        [sys.executable, "-c", script], cwd=str(REPO), env=env,
        capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, (
        f"child failed rc={proc.returncode}\nstdout tail:\n{proc.stdout[-3000:]}\n"
        f"stderr tail:\n{proc.stderr[-3000:]}")
    marker = "RESULT_JSON="
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(marker)]
    assert lines, proc.stdout[-2000:]
    result = json.loads(lines[-1][len(marker):])
    logs = "\n".join(
        ln for ln in (proc.stdout + "\n" + proc.stderr).splitlines()
        if not ln.startswith(marker)).lower()
    for path_text in (str(bundled), str(user_plugins), str(tmp_path)):
        logs = logs.replace(path_text.lower(), "<tmp>")
    assert "openclaw" not in logs, logs[-3000:]
    assert "clawdbot" not in logs, logs[-3000:]
    assert result["gateway_calls"] == 2
    assert result["system_response_hook"] is False
    for name in ("spoken", "typed"):
        assert result[name] == {"status": 200, "done": True, "response_ok": True}, result
