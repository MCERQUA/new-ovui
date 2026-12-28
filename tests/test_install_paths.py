"""Install paths without OpenClaw: compose files, setup-config.js, installer files.

The fresh install must work with the base compose file only. Every service in a
compose file the installers call must have an image or a build. setup-config.js
writes only .env (rights 600), keeps what the person wrote, and names no
OpenClaw setting. No installer file names OpenClaw.
"""
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parent.parent

INSTALLER_FILES = [
    ROOT / 'install' / 'npm' / 'index.js',
    ROOT / 'pinokio' / 'install.js',
    ROOT / 'pinokio' / 'start.js',
    ROOT / 'pinokio' / 'stop.js',
    ROOT / 'pinokio' / 'update.js',
    ROOT / 'install' / 'setup-config.js',
    ROOT / 'pinokio' / 'pinokio.js',
    ROOT / 'install' / 'diagnose.js',
]

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def _compose_files_named_in_installers():
    found = set()
    for rel in INSTALLER_FILES:
        text = _read(rel)
        for m in re.finditer(r"-f[\"'\s,]+([A-Za-z0-9_./-]+\.ya?ml)", text):
            found.add(m.group(1))
    return found


def test_installers_use_base_compose_only():
    used = _compose_files_named_in_installers()
    assert "compose.yml" in used, f"base compose not referenced: {sorted(used)}"
    other = used - {"compose.yml"}
    assert other == set(), f"installers still name other compose files: {sorted(other)}"
    for rel in INSTALLER_FILES:
        text = _read(rel)
        assert "install/container/docker-compose.local.yml" not in text, f"{rel} names docker-compose.local.yml"
        assert "docker-compose.openclaw.yml" not in text, f"{rel} names docker-compose.openclaw.yml"


def test_installer_compose_files_every_service_has_image_or_build():
    used = sorted(_compose_files_named_in_installers())
    assert used, "no compose file found in installer files"
    for rel in used:
        path = ROOT / rel
        assert path.is_file(), f"installer names missing compose file: {rel}"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        services = (data or {}).get("services") or {}
        assert services, f"{rel} has no services"
        for name, cfg in services.items():
            cfg = cfg or {}
            has_image = bool(str(cfg.get("image") or "").strip())
            has_build = bool(cfg.get("build"))
            assert has_image or has_build, (
                f"{rel}: service {name!r} has neither an image nor a build context"
            )


@pytest.mark.parametrize("rel", INSTALLER_FILES, ids=lambda path: path.name)
def test_installer_files_do_not_name_openclaw(rel):
    text = _read(rel)
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"openclaw|clawdbot", line, re.I):
            hits.append(f"{rel}:{i}: {line.strip()}")
    assert hits == [], "\n".join(hits)


def _clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("PINOKIO_")}
    return env


def _run_setup(cwd, extra_env=None):
    return subprocess.run(
        [NODE, str(ROOT / 'install' / 'setup-config.js')],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env={**_clean_env(), **(extra_env or {})},
        timeout=60,
    )


@needs_node
def test_setup_config_empty_folder_writes_only_env_600(tmp_path):
    r = _run_setup(tmp_path)
    assert r.returncode == 0, r.stderr
    entries = sorted(p.name for p in tmp_path.iterdir())
    assert entries == [".env"], entries
    env_path = tmp_path / ".env"
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600
    text = env_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        assert not re.search(r"openclaw|clawdbot", line, re.I), line
    # Model settings are there; Z.AI is the ready example; key may be blank.
    assert re.search(r"^AGENT_MODEL_URL=https://api\.z\.ai/api/anthropic$", text, re.M)
    assert re.search(r"^AGENT_MODEL=\S+$", text, re.M)
    assert re.search(r"^AGENT_MODEL_KEY=.*$", text, re.M)
    assert re.search(r"^SECRET_KEY=.+$", text, re.M)
    assert re.search(r"^PORT=5001$", text, re.M)
    assert "no model is connected" in r.stdout


@needs_node
def test_setup_config_twice_changes_nothing(tmp_path):
    assert _run_setup(tmp_path).returncode == 0
    env_path = tmp_path / ".env"
    before_bytes = env_path.read_bytes()
    before_mtime = env_path.stat().st_mtime_ns
    r = _run_setup(tmp_path)
    assert r.returncode == 0, r.stderr
    assert env_path.read_bytes() == before_bytes
    assert env_path.stat().st_mtime_ns == before_mtime
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600


@needs_node
def test_setup_config_keeps_person_values_and_adds_only_missing(tmp_path):
    env_path = tmp_path / ".env"
    original = (
        "# my own settings\n"
        "AGENT_MODEL_KEY" + "=" + "person-own-value\n"
        "MY_OTHER_SETTING=42\n"
        "PORT=6123\n"
    )
    env_path.write_text(original, encoding="utf-8")
    env_path.chmod(0o644)
    r = _run_setup(tmp_path, {
        "PINOKIO_AGENT_MODEL_KEY": "value-from-wizard-should-not-win",
        "PINOKIO_PORT": "7000",
    })
    assert r.returncode == 0, r.stderr
    text = env_path.read_text(encoding="utf-8")
    assert text.startswith(original)
    assert ("AGENT_MODEL_KEY" + "=" + "person-own-value") in text
    assert "value-from-wizard-should-not-win" not in text
    assert "MY_OTHER_SETTING=42" in text
    assert re.search(r"^PORT=6123$", text, re.M)
    # Added names only once, and existing names were not rewritten.
    assert text.count("AGENT_MODEL_KEY=") == 1
    assert text.count("PORT=") == 1
    assert re.search(r"^SECRET_KEY=.+$", text, re.M)
    assert re.search(r"^BIND_ADDRESS=127\.0\.0\.1$", text, re.M)
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600
    # Running again adds nothing.
    after = env_path.read_bytes()
    r2 = _run_setup(tmp_path)
    assert r2.returncode == 0, r2.stderr
    assert env_path.read_bytes() == after


@needs_node
def test_setup_config_with_model_key_prints_no_missing_notice(tmp_path):
    r = _run_setup(tmp_path, {"PINOKIO_AGENT_MODEL_KEY": "test-key-not-real"})
    assert r.returncode == 0, r.stderr
    assert "no model is connected" not in r.stdout


def test_model_status_notice_plain_words():
    from app.admin.model_status import NO_MODEL_MESSAGE, model_configured, startup_notice
    assert model_configured({"AGENT_MODEL_KEY": "x"}) is True
    assert model_configured({"AGENT_MODEL_KEY": "  "}) is False
    assert model_configured({}) is False
    assert startup_notice({}) == NO_MODEL_MESSAGE
    assert "no model is connected" in NO_MODEL_MESSAGE.lower()
    assert startup_notice({"AGENT_MODEL_KEY": "x"}) == ""


def test_compose_ports_are_loopback_by_default():
    base = yaml.safe_load(_read(ROOT / 'compose.yml'))
    ports = base["services"]["openvoiceui"]["ports"]
    assert "${BIND_ADDRESS:-127.0.0.1}:${PORT:-5001}:${PORT:-5001}" in ports
    addon = yaml.safe_load(_read(ROOT / 'plugins' / 'openclaw' / 'compose.yml'))
    openclaw_ports = addon["services"]["openclaw"]["ports"]
    for entry in openclaw_ports:
        assert str(entry).startswith("127.0.0.1:"), entry


def test_no_core_file_calls_openclaw_identity_scripts():
    skip_dirs = {"tests", "plugins", "tools", "docs", "runtime", "node_modules", ".git"}
    hits = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in skip_dirs for part in rel.parts):
            continue
        if rel.suffix not in {".js", ".py", ".json", ".sh", ".yml", ".yaml"}:
            continue
        if rel.name in {"inject-device-identity.js", "auto-approve-devices.js"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "inject-device-identity" in text or "auto-approve-devices" in text:
            hits.append(str(rel))
    assert hits == [], f"core files still call OpenClaw identity scripts: {hits}"


def test_health_ready_says_no_model_connected_when_key_blank(monkeypatch):
    from app.admin.health import CheckResult, readiness_http_response
    ok = CheckResult(healthy=True, message="All checks passed", details={"gateway": {"healthy": True}, "tts": {"healthy": True}})
    monkeypatch.delenv("AGENT_MODEL_KEY", raising=False)
    payload, code = readiness_http_response(ok)
    assert code == 200
    assert payload["model_notice"] and "no model is connected" in payload["model_notice"].lower()
    assert "model" not in payload["details"]
    monkeypatch.setenv("AGENT_MODEL_KEY", "test-key-not-real")
    payload2, _ = readiness_http_response(ok)
    assert payload2["model_notice"] is None


PINOKIO_SCRIPTS = [ROOT / 'pinokio' / 'install.js', ROOT / 'pinokio' / 'start.js', ROOT / 'pinokio' / 'stop.js', ROOT / 'pinokio' / 'update.js']


@needs_node
@pytest.mark.parametrize("script", PINOKIO_SCRIPTS, ids=lambda path: path.name)
def test_pinokio_runs_every_command_in_the_project_folder_with_files_that_exist(script):
    """Pinokio starts a command in the script's own folder unless the step names a path (kernel/api: cwd = script folder)."""
    out = subprocess.run([NODE, "-e", "console.log(JSON.stringify(require(process.argv[1])))", str(script)],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    steps = [step["params"] for step in json.loads(out.stdout)["run"] if step["method"] == "shell.run"]
    assert steps
    for params in steps:
        folder = (script.parent / params.get("path", ".")).resolve()
        assert folder == ROOT.resolve(), params
        messages = params["message"] if isinstance(params["message"], list) else [params["message"]]
        for name in re.findall(r"(?:-f|node)\s+(\S+\.(?:yml|js))", "\n".join(messages)):
            assert (folder / name).is_file(), name


@needs_node
def test_the_pinokio_menu_knows_when_it_is_installed(tmp_path):
    """The menu looks for the project's own .env and every link is a file next to it."""
    menu = ROOT / 'pinokio' / 'pinokio.js'
    code = """
      const path = require("path"), here = path.dirname(process.argv[1]), asked = [];
      const m = require(process.argv[1]);
      const info = {exists: p => { asked.push(path.resolve(here, p)); return process.argv[2] === "yes"; },
                    running: () => false, local: () => null};
      m.menu({}, info).then(items => console.log(JSON.stringify({asked, icon: path.resolve(here, m.icon),
        links: items.map(i => i.href).filter(h => h && !h.startsWith("http")).map(h => path.resolve(here, h))})));
    """
    for installed in ("yes", "no"):
        out = subprocess.run([NODE, "-e", code, str(menu), installed], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        seen = json.loads(out.stdout)
        assert seen["asked"] == [str(ROOT / ".env")]
        assert seen["links"] and all(os.path.isfile(link) for link in seen["links"]), seen
        assert os.path.isfile(seen["icon"])
