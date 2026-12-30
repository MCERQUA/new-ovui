"""The rest of app/ and web/ knows no OpenClaw add-on.

Covers host letter 017:
  * a guard that counts "openclaw" in app/ and web/ against the short named
    list of old places kept for existing installs,
  * the core with the add-on folder absent: the app starts, the key page shows
    no OpenClaw entry, health says nothing about it, no restart waits for it,
  * the add-on present with old saved files: same key files and setting names,
    no saved value printed, old model config file kept, health reports through
    the add-on's registered check,
  * the example-gateway add-on registers the same general hooks as a second
    user, so none of the hooks has "openclaw" in its name.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TENANT = "demo-tenant"
OLD_VALUE = "demo-value-before-0000"
NEW_VALUE = "demo-value-after-1111"

ALLOWED_OPENCLAW_PLACES = {
    "app/config/default.yaml": 1,    # operator's restart service list names the old service
    "app/config/loader.py": 1,       # saved setting OPENCLAW_WORKSPACE read as before
    "app/factory.py": 1,             # old /openclaw-ui socket address kept
    "web/start/desktop.html": 5,     # old tile ids and links kept for saved pages
}


def test_openclaw_name_in_app_and_web_only_at_named_old_places():
    found = {}
    for root_name in ("app", "web"):
        root = REPO / root_name
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO)
            if any(part in {"__pycache__", ".git", "node_modules"} for part in rel.parts):
                continue
            if path.suffix in {".pyc", ".pyo"}:
                continue
            data = path.read_bytes()
            if b"\x00" in data:
                continue
            text = data.decode("utf-8", errors="replace")
            count = sum(1 for line in text.splitlines() if "openclaw" in line.lower())
            if count:
                found[rel.as_posix()] = count
    assert found == ALLOWED_OPENCLAW_PLACES


def _clean_env() -> dict:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(("CLERK_", "VITE_CLERK_", "CLAWDBOT_", "OPENCLAW_")):
            env.pop(key, None)
    for key in (
        "AGENT_GATEWAY",
        "COMMS_BRAIN_URL",
        "VOICE_BRIDGE_URL",
        "VOICE_BRIDGE_PORT",
        "DOMAIN",
        "VAULT_USERNAME",
        "VAULT_CLIENTS_DIR",
        "VAULT_CATALOG_PATH",
        "CANVAS_REQUIRE_AUTH",
        "PROVISION_SERVICE_URL",
        "PROVISION_SERVICE_HOST",
        "PROVISION_SERVICE_PORT",
        "RESTART_VIA_BROKER",
        "VAULT_RESTART_VIA_DOCKER",
        "SEC059_TOKEN_FILE",
    ):
        env.pop(key, None)
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["RATELIMIT_ENABLED"] = "false"
    return env


def _copy_bundled_plugins(tmp_path: Path, with_openclaw: bool) -> Path:
    bundled = tmp_path / ("bundled-with" if with_openclaw else "bundled-without")
    bundled.mkdir()
    for entry in (REPO / "plugins").iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if entry.name == "openclaw" and not with_openclaw:
            continue
        shutil.copytree(
            entry,
            bundled / entry.name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    return bundled


def _setup_env(tmp_path: Path, *, with_openclaw: bool, agent_gateway: str, consumers: dict) -> tuple[dict, dict]:
    base = tmp_path / "work"
    clients = base / "clients"
    (clients / TENANT / "compose").mkdir(parents=True)
    platform = base / "platform"
    platform.mkdir()
    user_plugins = base / "user-plugins"
    user_plugins.mkdir()
    for name in ("db", "canvas-pages", "workspace", "code-workspace", "captures", "xdg"):
        (base / name).mkdir(parents=True, exist_ok=True)

    catalog = platform / ("platform-" + "cred" + "entials.json")
    catalog.write_text(json.dumps({
        "version": 1,
        "credentials": [{
            "id": "demo",
            "name": "Demo key",
            "type": "api_key",
            "env_var": "DEMO_KEY",
            "group": "Services",
            "consumers": consumers,
        }],
    }))

    bundled = _copy_bundled_plugins(tmp_path, with_openclaw)
    env = _clean_env()
    env.update({
        "BUNDLED_PLUGIN_DIR": str(bundled),
        "PLUGIN_DIR": str(user_plugins),
        "AGENT_GATEWAY": agent_gateway,
        "OVU_CLIENTS_ROOT": str(clients),
        "PLATFORM_CONFIG_DIR": str(platform),
        "XDG_CONFIG_HOME": str(base / "xdg"),
        "JAMBOT_TENANT": TENANT,
        "OVUI_DB_PATH": str(base / "db" / "usage.db"),
        "CANVAS_PAGES_DIR": str(base / "canvas-pages"),
        "WORKSPACE_DIR": str(base / "workspace"),
        "CODE_WORKSPACE_DIR": str(base / "code-workspace"),
        "CAPTURES_DIR": str(base / "captures"),
        "T_CLIENTS": str(clients),
        "T_PLATFORM": str(platform),
        "T_USER_PLUGINS": str(user_plugins),
        "T_CATALOG": str(catalog),
        "T_OAUTH": str(platform / "platform-oauth.json"),
        "T_OAUTH_ENV": str(platform / ".platform-oauth.env"),
    })
    paths = {
        "base": base,
        "clients": clients,
        "platform": platform,
        "catalog": catalog,
        "compose": clients / TENANT / "compose",
        "openclaw_config": clients / TENANT / "openclaw" / "openclaw.json",
    }
    return env, paths


def _run_child(code: str, env: dict, timeout: int = 120) -> tuple[dict, str, str]:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert proc.returncode == 0, (
        f"child failed rc={proc.returncode}\n"
        f"stdout tail:\n{proc.stdout[-3000:]}\nstderr tail:\n{proc.stderr[-3000:]}"
    )
    marker = "RESULT_JSON="
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(marker)]
    assert lines, f"no result marker in stdout:\n{proc.stdout[-2000:]}"
    return json.loads(lines[-1][len(marker):]), proc.stdout, proc.stderr


_VAULT_PATHS = r'''
tenant = "demo-tenant"
clients = Path(os.environ["T_CLIENTS"])
platform = Path(os.environ["T_PLATFORM"])
user_plugins = Path(os.environ["T_USER_PLUGINS"])
import app.keys.vault as vault
vault._CLIENTS_DIR = clients
vault._RUNTIME_VAULT_DIR = clients.parent / "no-runtime-vault"
vault._PLUGINS_DIR = user_plugins
vault._PLATFORM_CATALOG_PATH = Path(os.environ["T_CATALOG"])
vault._PLATFORM_OAUTH_PATH = Path(os.environ["T_OAUTH"])
vault._PLATFORM_OAUTH_ENV = Path(os.environ["T_OAUTH_ENV"])
vault._catalog_cache = None
vault._catalog_mtime = 0
vault.ensure_vault(tenant)
'''


def test_core_without_openclaw_starts_and_names_it_nowhere(tmp_path):
    env, _ = _setup_env(
        tmp_path,
        with_openclaw=False,
        agent_gateway="tmux-agent",
        consumers={"openvoiceui": {}, "openclaw": {}, "example-gateway": {}},
    )
    code = r'''
import json, os, sys
from pathlib import Path
''' + _VAULT_PATHS + r'''
import app.main as server
app = server.app
app.config["TESTING"] = True
client = app.test_client()

out = {}
out["root"] = client.get("/").status_code
out["health_live"] = client.get("/health/live").status_code

from app.plugins import hooks
out["key_destinations"] = sorted(d.get("id") for d in hooks.get_key_destinations())
out["health_checks"] = sorted(
    [[p.get("name"), p.get("gateway_id"), p.get("default_host")] for p in hooks.get_health_checks()],
    key=lambda row: row[0],
)
out["workspace_folders"] = [str(p) for p in hooks.get_workspace_folders()]

from app.talk.gateway_manager import gateway_manager
out["gateways"] = sorted(gateway_manager._gateways.keys())

import app.admin.health as health
out["default_host"] = health._default_gateway_host()
out["comms_target"] = list(health._comms_brain_target())

health._active_gateway_id = lambda: "comms-brain"
def _refused(*args, **kwargs):
    raise OSError("Connection refused")
health.urllib.request.urlopen = _refused
r = client.get("/health/ready")
payload = r.get_json(silent=True) or {}
gateway = (payload.get("details") or {}).get("gateway") or {}
out["ready"] = {
    "status": r.status_code,
    "gateway": gateway,
    "has_openclaw": "openclaw" in r.get_data(as_text=True).lower(),
}

r = client.get("/api/vault/credentials")
data = r.get_json(silent=True) or {}
demo = None
for group in data.get("groups", []):
    for cred in group.get("credentials", []):
        if cred.get("id") == "demo":
            demo = cred
out["keys"] = {
    "status": r.status_code,
    "consumers": sorted((demo or {}).get("consumers", [])),
    "has_openclaw": "openclaw" in r.get_data(as_text=True).lower(),
    "model_choice": data.get("model_choice"),
}

import app.admin.host_broker as host_broker
out["broker_services"] = list(host_broker._restart_services())

print("RESULT_JSON=" + json.dumps(out))
sys.stdout.flush()
os._exit(0)
'''
    result, stdout, stderr = _run_child(code, env)

    log_text = "\n".join(
        line for line in (stdout + "\n" + stderr).splitlines()
        if not line.startswith("RESULT_JSON=")
    ).lower()
    for path_text in (str(tmp_path), str(tmp_path.resolve())):
        log_text = log_text.replace(path_text.lower(), "<tmp>")
    assert "openclaw" not in log_text, log_text[-3000:]

    assert result["root"] == 200
    assert result["health_live"] == 200
    assert result["key_destinations"] == ["example-gateway"]
    assert result["health_checks"] == [["example-gateway-health", "example-gateway", None]]
    assert result["workspace_folders"] == ["/app/runtime/workspace/ExampleGateway"]
    assert "example-gateway" in result["gateways"]
    assert "openclaw" not in result["gateways"]
    assert result["default_host"] == "127.0.0.1"
    assert result["comms_target"] == ["127.0.0.1", 18797]
    assert result["ready"]["status"] in (200, 503)
    assert result["ready"]["gateway"]["healthy"] is False
    assert "not set up" in result["ready"]["gateway"]["message"]
    assert "unreachable" not in result["ready"]["gateway"]["message"]
    assert result["ready"]["has_openclaw"] is False
    assert result["keys"]["status"] == 200
    assert result["keys"]["consumers"] == ["example-gateway", "openvoiceui"]
    assert result["keys"]["has_openclaw"] is False
    assert "openclaw" not in json.dumps(result["keys"]["model_choice"]).lower()
    assert result["broker_services"] == ["openvoiceui", "openclaw"]


def test_openclaw_addon_present_keeps_old_keys_files_and_health(tmp_path):
    env, paths = _setup_env(
        tmp_path,
        with_openclaw=True,
        agent_gateway="openclaw",
        consumers={"openvoiceui": {}, "openclaw": {}},
    )
    paths["compose"].mkdir(parents=True, exist_ok=True)
    (paths["compose"] / ".openclaw.env").write_text(
        f"# saved before\nDEMO_KEY={OLD_VALUE}\nOTHER_SETTING=keep-me\n"
    )
    (paths["compose"] / ".env").write_text(
        f"# app file\nAPP_KEEP=yes\nDEMO_KEY={OLD_VALUE}\n"
    )
    paths["openclaw_config"].parent.mkdir(parents=True, exist_ok=True)
    paths["openclaw_config"].write_text(json.dumps({
        "agents": {
            "defaults": {
                "model": {"primary": "vendor/old-primary", "fallbacks": ["vendor/old-fallback"]},
                "keeper": {"note": "keep"},
            }
        },
        "other": {"keep": True},
    }))
    env.update({
        "CLAWDBOT_AUTH_TOKEN": "demo-addon-token",
        "CLAWDBOT_GATEWAY_URL": "ws://127.0.0.1:18789",
        "T_OLD_VALUE": OLD_VALUE,
        "T_NEW_VALUE": NEW_VALUE,
    })
    code = r'''
import json, os, socket, sys
from pathlib import Path
''' + _VAULT_PATHS + r'''
import app.main as server
app = server.app
app.config["TESTING"] = True
client = app.test_client()

out = {}
compose = clients / tenant / "compose"
before_files = sorted(p.name for p in compose.iterdir())

scheduled = []
vault._schedule_container_restart = scheduled.append
to_restart = sorted(vault.set_credential(tenant, "demo", value=os.environ["T_NEW_VALUE"]))
out["vault_save"] = {
    "before_files": before_files,
    "after_files": sorted(p.name for p in compose.iterdir()),
    "to_restart": to_restart,
    "scheduled": sorted(scheduled),
}

r = client.get("/api/vault/credentials")
data = r.get_json(silent=True) or {}
demo = None
for group in data.get("groups", []):
    for cred in group.get("credentials", []):
        if cred.get("id") == "demo":
            demo = cred
text = r.get_data(as_text=True)
out["keys"] = {
    "status": r.status_code,
    "consumers": sorted((demo or {}).get("consumers", [])),
    "has_openclaw": "openclaw" in text.lower(),
    "unmasked_new": os.environ["T_NEW_VALUE"] in text,
    "unmasked_old": os.environ["T_OLD_VALUE"] in text,
    "model_choice": data.get("model_choice"),
}

out["model"] = {
    "before": vault.get_current_model_selection(tenant),
    "write": vault.set_model_selection(tenant, primary="vendor/new-primary", fallback="vendor/new-fallback"),
    "after": vault.get_current_model_selection(tenant),
}

from app.plugins import hooks
dests = {d.get("id"): d for d in hooks.get_key_destinations()}
def _dest_view(d):
    mc = d.get("model_config") or {}
    return {
        "id": d.get("id"),
        "label": d.get("label"),
        "env_file": d.get("env_file"),
        "service": d.get("service"),
        "container_name": d.get("container_name"),
        "model_config": {
            "provider_type": mc.get("provider_type"),
            "default": mc.get("default"),
            "read": callable(mc.get("read")),
            "write": callable(mc.get("write")),
        },
    }
out["key_destinations"] = {k: _dest_view(v) for k, v in sorted(dests.items())}
out["health_checks"] = sorted(
    [[p.get("name"), p.get("gateway_id"), p.get("default_host"), callable(p.get("check"))]
     for p in hooks.get_health_checks()],
    key=lambda row: row[0],
)
out["workspace_folders"] = [str(p) for p in hooks.get_workspace_folders()]

from app.talk.gateway_manager import gateway_manager
out["gateways"] = sorted(gateway_manager._gateways.keys())

import app.admin.health as health
health._active_gateway_id = lambda: "openclaw"
token = os.environ["CLAWDBOT_AUTH_TOKEN"]

os.environ.pop("CLAWDBOT_AUTH_TOKEN", None)
r_no_token = health._check_gateway()
os.environ["CLAWDBOT_AUTH_TOKEN"] = token
os.environ.pop("CLAWDBOT_GATEWAY_URL", None)
r_no_url = health._check_gateway()

s = socket.socket()
s.bind(("127.0.0.1", 0))
dead_port = s.getsockname()[1]
s.close()
os.environ["CLAWDBOT_GATEWAY_URL"] = f"ws://127.0.0.1:{dead_port}"
r_dead = health._check_gateway()

live = socket.socket()
live.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
live.bind(("127.0.0.1", 0))
live.listen(8)
live_port = live.getsockname()[1]
os.environ["CLAWDBOT_GATEWAY_URL"] = f"ws://127.0.0.1:{live_port}"
r_live = health._check_gateway()
hook_live = health._check_hook_health("openclaw")
r = client.get("/health/ready")
payload = r.get_json(silent=True) or {}
gateway = (payload.get("details") or {}).get("gateway") or {}
live.close()

os.environ.pop("CLAWDBOT_GATEWAY_URL", None)
example = health._check_hook_health("example-gateway")
out["health"] = {
    "no_token": [r_no_token.healthy, r_no_token.message],
    "no_url": [r_no_url.healthy, r_no_url.message],
    "dead": [r_dead.healthy, r_dead.message],
    "live": [r_live.healthy, r_live.message],
    "hook_live": [hook_live.healthy, hook_live.message] if hook_live is not None else None,
    "ready": {"status": r.status_code, "gateway": gateway},
    "example": [example.healthy, example.message] if example is not None else None,
    "default_host": health._default_gateway_host(),
    "comms_target": list(health._comms_brain_target()),
}

print("RESULT_JSON=" + json.dumps(out))
sys.stdout.flush()
os._exit(0)
'''
    result, stdout, stderr = _run_child(code, env)

    # hooks: openclaw and the example gateway use the same general hooks
    assert sorted(result["key_destinations"]) == ["example-gateway", "openclaw"]
    assert result["key_destinations"]["openclaw"] == {
        "id": "openclaw",
        "label": "your agent",
        "env_file": ".openclaw.env",
        "service": "openclaw",
        "container_name": "openclaw",
        "model_config": {
            "provider_type": "openclaw_provider",
            "default": True,
            "read": True,
            "write": True,
        },
    }
    assert result["key_destinations"]["example-gateway"] == {
        "id": "example-gateway",
        "label": "Example gateway",
        "env_file": ".example-gateway.env",
        "service": "example-gateway",
        "container_name": "example-gateway",
        "model_config": {
            "provider_type": "example_gateway_provider",
            "default": False,
            "read": True,
            "write": True,
        },
    }
    assert result["health_checks"] == [
        ["example-gateway-health", "example-gateway", None, True],
        ["openclaw-gateway", "openclaw", "openclaw", True],
    ]
    assert result["workspace_folders"] == [
        "/app/runtime/workspace/ExampleGateway",
        "/app/runtime/workspace/Agent",
        "/app/runtime/openclaw-workspace",
    ]
    assert "openclaw" in result["gateways"]
    assert "example-gateway" in result["gateways"]

    # saved key keeps the same files and setting names, old file lines stay
    save = result["vault_save"]
    assert save["before_files"] == [".env", ".openclaw.env"]
    assert save["after_files"] == [".env", ".openclaw.env"]
    assert save["to_restart"] == ["openclaw-demo-tenant", "openvoiceui-demo-tenant"]
    assert save["scheduled"] == ["openclaw-demo-tenant", "openvoiceui-demo-tenant"]
    openclaw_env = (paths["compose"] / ".openclaw.env").read_text()
    assert "# saved before" in openclaw_env
    assert "OTHER_SETTING=keep-me" in openclaw_env
    assert f"DEMO_KEY={NEW_VALUE}" in openclaw_env
    assert OLD_VALUE not in openclaw_env
    app_env = (paths["compose"] / ".env").read_text()
    assert "# app file" in app_env
    assert "APP_KEEP=yes" in app_env
    assert f"DEMO_KEY={NEW_VALUE}" in app_env
    assert OLD_VALUE not in app_env

    # key page sees the add-on; no full saved value printed anywhere
    assert result["keys"]["status"] == 200
    assert result["keys"]["consumers"] == ["openclaw", "openvoiceui"]
    assert result["keys"]["has_openclaw"] is True
    assert result["keys"]["unmasked_new"] is False
    assert result["keys"]["unmasked_old"] is False
    assert result["keys"]["model_choice"]["framework"] == "openclaw"
    assert result["keys"]["model_choice"]["supported"] is True
    assert OLD_VALUE not in stdout and OLD_VALUE not in stderr
    assert NEW_VALUE not in stdout and NEW_VALUE not in stderr

    # model selection uses the same old config file and keeps other fields
    assert result["model"]["before"] == {"primary": "vendor/old-primary", "fallback": "vendor/old-fallback"}
    assert result["model"]["write"] == {"ok": True}
    assert result["model"]["after"] == {"primary": "vendor/new-primary", "fallback": "vendor/new-fallback"}
    cfg = json.loads(paths["openclaw_config"].read_text())
    assert cfg["agents"]["defaults"]["model"]["primary"] == "vendor/new-primary"
    assert cfg["agents"]["defaults"]["model"]["fallbacks"] == ["vendor/new-fallback"]
    assert cfg["agents"]["defaults"]["keeper"] == {"note": "keep"}
    assert cfg["other"] == {"keep": True}

    # health goes through the add-on's registered check
    health = result["health"]
    assert health["no_token"] == [False, "CLAWDBOT_AUTH_TOKEN not set"]
    assert health["no_url"] == [False, "CLAWDBOT_GATEWAY_URL not set"]
    assert health["dead"][0] is False and health["dead"][1].startswith("Gateway unreachable:")
    assert health["live"][0] is True and health["live"][1].startswith("Gateway reachable (127.0.0.1:")
    assert health["hook_live"] == health["live"]
    assert health["ready"]["status"] in (200, 503)
    assert health["ready"]["gateway"]["healthy"] is True
    assert health["ready"]["gateway"]["message"].startswith("Gateway reachable (127.0.0.1:")
    assert health["example"] == [True, "example-gateway is set up"]
    assert health["default_host"] == "openclaw"
    assert health["comms_target"] == ["openclaw", 18797]
