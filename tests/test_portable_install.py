"""Keep operator infrastructure out of the distributable tree."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = re.compile(
    rb"jam-?bot\.com|178\.156\.|100\.(?:99|117)\.|/mnt/(?:clients|system|shared)|agent-mesh",
    re.I,
)


def test_no_operator_addresses():
    # Counts also fail when another team retires a reference. Shrink this list then.
    expected = {"app/keys/vault.py": 2, "app/keys/vault_routes.py": 1,
                "app/talk/conversation.py": 1}
    found = {}
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    for name in paths:
        if not name or name.startswith(("tests/", "tools/")) or name == "docs/CHANGELOG.md":
            continue
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data[:8000] and (count := len(PRIVATE.findall(data))):
            found[name] = count
    assert found == expected


def test_legacy_queue_requires_addon(monkeypatch):
    from app.admin import host_broker
    from app.plugins import plugins

    monkeypatch.setenv("OVU_MESH_DOMAIN", "lanes.test")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(
        AssertionError("no command allowed")))
    monkeypatch.setattr(plugins, "get_hook", lambda name: None)
    assert not host_broker.queue_vision_task_legacy("demo", "subject", "body")
    calls = []
    monkeypatch.setattr(plugins, "get_hook", {"queue_mesh_task": lambda **kw: calls.append(kw) or True}.get)
    assert host_broker.queue_vision_task_legacy("demo", "subject", "body")
    assert calls[0]["tenant"] == "demo"
