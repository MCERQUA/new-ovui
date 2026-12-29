"""Codex 0.179.0 PTY recordings. The local test provider streamed 36 rows without credentials."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.bridge import TmuxDriver, load_cli_config
from app.admin.health import _check_registered

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "agent"
SCREENS = json.loads((ROOT / "tests/fakes/codex_screens.json").read_text())
UNKNOWN = "waiting_for_person"


def driver(name, screen):
    cfg = load_cli_config(name, AGENT / "clis" / f"{name}.json")
    tmux = TmuxDriver("test", cfg)
    tmux.is_alive = lambda: True
    tmux.capture = lambda: screen
    return tmux


@pytest.mark.parametrize("frame,expected", [
    ("login", "needs_login"), ("ready", "ready"), ("busy", "busy"),
    ("answer_start", "busy"), ("answer_middle", "busy"), ("answer_end", "busy"),
    ("complete", "ready"),
])
def test_recorded_codex_screen(frame, expected):
    screen = "\n".join(SCREENS[frame])
    assert driver("codex", screen).state() == expected
    assert driver("claude", screen).state() == UNKNOWN


@pytest.mark.parametrize("screen,expected", [
    ("❯", "ready"), ("✻ Thinking… (esc to interrupt)", "busy"),
    ("Please run /login", "needs_login"),
])
def test_other_direction(screen, expected):
    assert driver("codex", screen).state() == UNKNOWN
    assert driver("claude", screen).state() == expected


def test_unknown_never_guesses_or_echoes(monkeypatch):
    for text in ("$", ">", "› List the rows", "Choose a workspace"):
        d = driver("codex", text)
        assert d.state() == d.state(active_turn=True) == UNKNOWN
    gw = SimpleNamespace(is_configured=lambda: True, get_agent_info=lambda: {"state": UNKNOWN})
    manager = SimpleNamespace(get=lambda gid: gw)
    monkeypatch.setitem(sys.modules, "app.talk.gateway_manager", SimpleNamespace(gateway_manager=manager))
    result = _check_registered("tmux-agent")
    assert not result.healthy and result.message == "this program's screen is not known"


@pytest.mark.parametrize("cli,package", [
    ("claude", "@anthropic-ai/claude-code@"), ("codex", "@openai/codex@"),
    ("custom", None), ("typo", None),
])
def test_real_docker_selection_with_stub_installers(cli, package):
    docker = (AGENT / "Dockerfile").read_text()
    selector = docker[docker.index("RUN case ")+4:].split("esac", 1)[0] + "esac"
    shell = 'npm() { echo "$@"; }\ncodex() { echo "$@"; }\n' + selector
    p = subprocess.run(["sh", "-c", shell], capture_output=True, text=True,
                       env={"AGENT_CLI": cli, "CODEX_VERSION": "1", "CLAUDE_CODE_VERSION": "2"})
    if cli == "typo":
        assert p.returncode == 64 and "Unknown AGENT_CLI" in p.stderr
    else:
        assert p.returncode == 0
    installs = [line for line in p.stdout.splitlines() if line.startswith("install ")]
    assert len(installs) == int(package is not None)
    if package:
        assert package in installs[0]


def test_codex_entrypoint_and_model_argument(tmp_path):
    import os

    home = tmp_path / "home"
    workspace = tmp_path / "work"
    skill = tmp_path / "skills" / "example"
    skill.mkdir(parents=True)
    fake = tmp_path / "tmux"
    fake.write_text('#!/bin/sh\n[ "$1" = has-session ] && exit 1\nprintf "%s\\n" "$@" > "$HOME/argv"\n')
    fake.chmod(0o755)
    # Stop just before starting the long-running HTTP server.
    fake_python = tmp_path / "python3"
    fake_python.write_text('#!/bin/sh\n[ "$1" = /usr/local/bin/agent-bridge.py ] && exit 0\n'
                           f'exec "{sys.executable}" "$@"\n')
    fake_python.chmod(0o755)
    env = dict(PATH=f"{tmp_path}:{os.environ['PATH']}", HOME=str(home),
               AGENT_WORKSPACE=str(workspace), AGENT_CLI="codex", AGENT_MODEL="test model",
               AGENT_CLIS_DIR=str(AGENT / "clis"), AGENT_SKILLS_SRC=str(skill.parent),
               AGENT_INSTRUCTIONS_SRC=str(AGENT / "AGENT.md"),
               AGENT_STATE_DIR=str(tmp_path / "state"), AGENT_TOKEN_FILE=str(tmp_path / "run/token"))
    subprocess.run(["bash", str(AGENT / "entrypoint.sh")], env=env, check=True)
    assert (home / "argv").read_text().splitlines()[-5:] == [
        "codex", "--no-daemon", "--no-alt-screen", "--model", "test model"]
    assert (workspace / "AGENTS.md").read_bytes() == (AGENT / "AGENT.md").read_bytes()
    assert (home / ".agents/skills/example").resolve() == skill
    assert not (home / ".codex").exists()


def test_admin_route_reports_unknown_without_terminal_text(monkeypatch):
    from flask import Flask
    from app.admin import admin, health
    from app.talk.gateway_manager import gateway_manager

    gw = SimpleNamespace(is_configured=lambda: True, get_agent_info=lambda: {
        "state": UNKNOWN, "screen_tail": ["private input"]})
    monkeypatch.setattr(gateway_manager, "get", lambda gid: gw)
    monkeypatch.setattr(health, "_active_gateway_id", lambda: "tmux-agent")
    monkeypatch.setattr(admin, "_active_gateway_id", lambda: "tmux-agent")
    monkeypatch.setattr(admin, "_rpc_gateway_id", lambda: None)
    with Flask(__name__).test_request_context("/api/admin/gateway/status"):
        response = admin.gateway_status()
        assert response.json["connected"] is False
        assert response.json["message"] == "this program's screen is not known"
        assert "private input" not in response.get_data(as_text=True)


# Claude Code 2.1.358 recordings, plus a narrowed replay and a quoted-answer control.
CLAUDE_SCREENS = json.loads((ROOT / "tests/fakes/claude_screens.json").read_text())


@pytest.mark.parametrize("frame,expected", [
    ("working", "busy"), ("idle", "ready"), ("narrow", "busy"), ("quoted", "ready"),
])
def test_claude_transcript_is_not_pending_input(frame, expected):
    screen = "\n".join(CLAUDE_SCREENS[frame])
    marker = "TURN t-1 FILE"
    for name, state in (("claude", expected), ("codex", UNKNOWN)):
        terminal = driver(name, screen)
        assert (terminal.state(), terminal.line_still_in_box(marker)) == (state, False)
    for name, prompt in (("claude", "❯"), ("codex", "›")):
        composer = driver(name, f"{prompt} {marker} /tmp/input\n────────────")
        assert composer.line_still_in_box(marker)
