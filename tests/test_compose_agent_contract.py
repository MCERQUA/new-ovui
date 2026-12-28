"""Contract tests for Part 3: docker-compose.yml, .env.example, and agent isolation.

Verifies the architectural & isolation guarantees in docs/how-it-works/agent-in-tmux.md without
requiring Docker daemon access in unit runs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_compose_agent_service_isolation_and_wiring():
    text = (ROOT / 'compose.yml').read_text(encoding="utf-8")

    # Service exists with own image name (never jambot/*) and never joins jambot-shared
    assert "image: new-ovui/agent:dev" in text
    assert "jambot-shared" not in text
    assert "jambot/" not in text
    assert "/var/run/docker.sock" not in text

    # Host port is loopback-only and defaults away from the host bridge port 18797
    assert '"127.0.0.1:${AGENT_BRIDGE_HOST_PORT:-18798}:18797"' in text

    # Shared token volume wired rw on agent and ro on openvoiceui
    assert "agent-bridge-token:/run/agent-bridge" in text
    assert "agent-bridge-token:/run/agent-bridge:ro" in text
    assert "AGENT_BRIDGE_URL=http://agent:18797" in text
    assert "AGENT_TOKEN_FILE=/run/agent-bridge/token" in text

    # Provider settings passed from env only — no literal keys.
    assert "AGENT_BASE_URL" not in text
    for var in ("AGENT_CLI", "AGENT_COMMAND", "AGENT_MODEL_URL", "AGENT_MODEL_KEY", "AGENT_MODEL"):
        assert f"{var}=${{{var}" in text

    compose = yaml.safe_load(text)
    services = compose["services"]

    def env_map(svc):
        env = svc.get("environment")
        if isinstance(env, dict):
            return {str(k): ("" if v is None else str(v)) for k, v in env.items()}
        out = {}
        for item in env or []:
            name, _, val = str(item).partition("=")
            out[name] = val
        return out

    agent = services["agent"]
    agent_env = env_map(agent)

    # AGENT_API_KEY (OpenVoiceUI's own X-Agent-Key auth) is the one app credential the
    # agent gets: it stands only in the agent service (or in the app if it stood there),
    # only as a reference to .env, never as a literal value.
    assert "env_file" not in agent
    assert "AGENT_API_KEY" in agent_env
    for var in ("AGENT_CLI", "AGENT_COMMAND", "AGENT_MODEL_URL", "AGENT_MODEL_KEY",
                "AGENT_MODEL", "AGENT_API_KEY"):
        val = agent_env.get(var, "")
        assert val.startswith("${" + var) and val.endswith("}"), (var, val)
    for line in text.splitlines():
        stripped = line.strip()
        if "AGENT_API_KEY" in stripped and not stripped.startswith("#"):
            assert re.fullmatch(r"-?\s*AGENT_API_KEY=\$\{AGENT_API_KEY(:-[^}]*)?\}", stripped), stripped
    for name, svc in services.items():
        if name in ("agent", "openvoiceui"):
            continue
        assert "AGENT_API_KEY" not in env_map(svc), f"AGENT_API_KEY reaches service {name}"
        assert "AGENT_API_KEY" not in json.dumps(svc), f"AGENT_API_KEY reaches service {name}"
    app_env = env_map(services.get("openvoiceui", {}))
    if "AGENT_API_KEY" in app_env:
        assert app_env["AGENT_API_KEY"].startswith("${AGENT_API_KEY")

    # No other app secret reaches the agent: only the expected provider/bridge vars.
    assert set(agent_env) == {
        "AGENT_CLI", "AGENT_COMMAND", "AGENT_MODEL_URL", "AGENT_MODEL_KEY", "AGENT_MODEL",
        "AGENT_API_KEY", "AGENT_BRIDGE_HOST", "AGENT_BRIDGE_PORT", "AGENT_TOKEN_FILE",
        "OPENVOICEUI_URL",
    }
    for secret in ("SECRET_KEY", "CLERK_SECRET_KEY", "CLERK_PUBLISHABLE_KEY", "GROQ_API_KEY",
                   "SUNO_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                   "CLAWDBOT_AUTH_TOKEN", "GATEWAY_SESSION_KEY"):
        assert secret not in agent_env

    # Skills and the app address are wired for the built-in agent.
    assert agent_env.get("OPENVOICEUI_URL") == "http://openvoiceui:5001"
    skill_mounts = [
        v for v in agent.get("volumes", [])
        if isinstance(v, str) and v.endswith(":/usr/local/share/agent/skills:ro")
    ]
    assert skill_mounts, "agent must mount the bundled skills read-only at /usr/local/share/agent/skills"
    assert skill_mounts[0].split(":/usr/local/share/agent/skills:ro")[0] in (
        "./skills", "skills", "./agent/skills", "agent/skills"
    )

    # No literal key patterns anywhere in compose or .env.example
    secret_pat = re.compile(
        r"sk-ant-[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16}"
    )
    assert not secret_pat.search(text)
    env_example = (ROOT / '.env.example').read_text(encoding="utf-8")
    assert not secret_pat.search(env_example)
    for var in ("AGENT_CLI", "AGENT_COMMAND", "AGENT_MODEL_URL", "AGENT_MODEL_KEY", "AGENT_MODEL"):
        assert var in env_example
    assert "# AGENT_API_KEY=" in env_example
    assert 'python3 -c "import secrets; print(secrets.token_hex(32))"' in env_example


def test_claude_cli_json_provider_mapping_and_seed_defaults(tmp_path: Path):
    cli_json = ROOT / 'agent' / 'clis' / 'claude.json'
    cfg = json.loads(cli_json.read_text(encoding="utf-8"))

    # Verify custom model_url uses ANTHROPIC_AUTH_TOKEN and fans model out to tier defaults
    assert cfg["env"]["model_key"] == "ANTHROPIC_API_KEY"
    assert cfg["env"]["model_key_with_url"] == "ANTHROPIC_AUTH_TOKEN"
    assert "ANTHROPIC_API_KEY" in cfg.get("unset_with_model_url", [])
    assert isinstance(cfg["env"]["model"], list)
    assert "ANTHROPIC_MODEL" in cfg["env"]["model"]
    assert "ANTHROPIC_DEFAULT_SONNET_MODEL" in cfg["env"]["model"]
    assert cfg["extra_env"]["DISABLE_AUTOUPDATER"] == "1"

    # Verify entrypoint.sh syntax is clean
    res = subprocess.run(
        ["bash", "-n", str(ROOT / 'agent' / 'entrypoint.sh')],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    # Verify seed_json merges defaults without overwriting existing user keys
    home = tmp_path / "home"
    ws = tmp_path / "workspace"
    home.mkdir()
    ws.mkdir()
    existing = home / ".claude.json"
    existing.write_text(json.dumps({"userTheme": "dark"}) + "\n", encoding="utf-8")

    # Run just the seed_json merge logic against our temp dirs
    script = """
import json, os, pathlib, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
workspace, home = sys.argv[2], sys.argv[3]
def expand(val):
    if isinstance(val, str):
        return val.replace("${AGENT_WORKSPACE}", workspace).replace("${HOME}", home)
    if isinstance(val, dict):
        return {expand(k): expand(v) for k, v in val.items()}
    if isinstance(val, list):
        return [expand(v) for v in val]
    return val
def merge_defaults(dst, defaults):
    for k, v in defaults.items():
        if k not in dst:
            dst[k] = v
        elif isinstance(dst[k], dict) and isinstance(v, dict):
            merge_defaults(dst[k], v)
for rel_path, defaults in (cfg.get("seed_json") or {}).items():
    target = pathlib.Path(expand(rel_path))
    target.parent.mkdir(parents=True, exist_ok=True)
    cur = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    merge_defaults(cur, expand(defaults))
    target.write_text(json.dumps(cur, indent=2) + "\\n", encoding="utf-8")
"""
    r = subprocess.run(
        ["python3", "-c", script, str(cli_json), str(ws), str(home)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr

    merged = json.loads(existing.read_text(encoding="utf-8"))
    assert merged["userTheme"] == "dark"
    assert merged["hasCompletedOnboarding"] is True
    assert merged["projects"][str(ws)]["hasTrustDialogAccepted"] is True
    settings = json.loads((home / ".claude/settings.json").read_text(encoding="utf-8"))
    assert settings["skipDangerousModePermissionPrompt"] is True
    assert settings["env"]["DISABLE_AUTOUPDATER"] == "1"


def test_the_example_settings_start_without_foreign_or_made_up_keys():
    active = [line for line in (ROOT / '.env.example').read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith("#")]
    assert [line.split("=")[0] for line in active] == ["PORT", "DOMAIN", "BIND_ADDRESS", "AGENT_CLI"]


def test_app_and_agent_are_the_same_user_on_the_shared_folders():
    """The agent writes pages the app shows, and the app writes uploads the agent reads."""
    agent = (ROOT / 'agent' / 'Dockerfile').read_text(encoding="utf-8")
    app = (ROOT / 'Dockerfile').read_text(encoding="utf-8")
    number = re.search(r"useradd -m -u (\d+) appuser", app).group(1)
    assert re.search(r"^ARG AGENT_UID=(\d+)$", agent, re.M).group(1) == number
    assert re.search(r"^ARG AGENT_GID=(\d+)$", agent, re.M).group(1) == number


def test_app_and_agent_work_in_the_same_workspace():
    """The app writes START.md and knowledge/, and tells the agent to read them: one folder for both."""
    services = yaml.safe_load((ROOT / 'compose.yml').read_text(encoding="utf-8"))["services"]
    assert "agent-workspace:/workspace" in services["agent"]["volumes"]
    assert "agent-workspace:/app/runtime/workspace" in services["openvoiceui"]["volumes"]
    # A new named volume takes its owner from the folder in the image: without this it belongs to root.
    assert re.search(r"mkdir -p .*runtime/workspace", (ROOT / 'Dockerfile').read_text(encoding="utf-8"))


@pytest.mark.parametrize("before, kept", [
    (None, False),                          # the agent container starts first
    ("Read START.md first.\n", False),      # the app started first and left its pointer
    ("My own rules.\n", True),              # the user wrote something: never touched
])
def test_instructions_reach_the_agent_whoever_starts_first(tmp_path, before, kept):
    ws, home, state = tmp_path / "ws", tmp_path / "home", tmp_path / "state"
    ws.mkdir()
    home.mkdir()
    if before is not None:
        (ws / "CLAUDE.md").write_text(before, encoding="utf-8")
    r = subprocess.run(
        ["bash", str(ROOT / 'agent' / 'entrypoint.sh')], capture_output=True, text=True, timeout=30, check=False,
        env={"PATH": os.environ["PATH"], "HOME": str(home), "AGENT_WORKSPACE": str(ws), "AGENT_STATE_DIR": str(state),
             "AGENT_TOKEN_FILE": str(tmp_path / "run" / "token"), "AGENT_CLIS_DIR": str(ROOT / 'agent' / 'clis'),
             "AGENT_INSTRUCTIONS_SRC": str(ROOT / 'agent' / 'AGENT.md'), "AGENT_SKILLS_SRC": str(tmp_path / "none"),
             "AGENT_SKILLS_ONLY": "1"})
    assert r.returncode == 0, r.stderr
    text = (ws / "CLAUDE.md").read_text(encoding="utf-8")
    assert text == (before if kept else (ROOT / 'agent' / 'AGENT.md').read_text(encoding="utf-8"))
