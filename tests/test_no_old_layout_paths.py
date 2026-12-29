"""Old-layout paths must not remain in comments or code under web/, app/, plugins/.

The clean layout moved the old root server.py to app/main.py and split routes/
and services/ into app/ and plugins/.  This check catches stale path tokens in
comments, docstrings and prose-like configuration.  It also exercises the
terminal verification scripts and the OpenClaw version bump script, which copy
or edit files at those paths and otherwise fail at run time.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent

SCAN_DIRS = ("web", "app", "plugins")
EXTRA_FILES = (ROOT / "Dockerfile",)
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", "runtime", ".venv", "venv"}
TEXT_SUFFIXES = {
    ".py", ".js", ".mjs", ".cjs", ".html", ".css", ".json", ".md",
    ".sh", ".c", ".h", ".yml", ".yaml", ".txt", ".toml", ".conf", ".service", ".sql",
}

# A path starting with routes/ or services/ (not an /api/... URL path, which has
# a leading slash), or the old terminal-sandbox deploy folder.
OLD_ROOT_PATH_RE = re.compile(
    r"(?<![\w./-])((?:routes|services)/[A-Za-z0-9_./-]*|deploy/terminal-sandbox(?:/[A-Za-z0-9_./-]*)?)"
)
# server.py alone or as a full path, e.g. /app/server.py or plugins/.../server.py.
SERVER_PY_RE = re.compile(r"(?<![\w.-])((?:[A-Za-z0-9_./-]+/)?server\.py)")
# The old root app.py became app/factory.py; no app.py file exists in the tree.
APP_PY_RE = re.compile(r"(?<![\w./-])(app\.py)(?![\w.-])")

# Legitimate remaining names, each with a reason.
ALLOWED = {
    ("plugins/maps/maps.py", "routes/legs/steps"):
        "Google Directions API response field named routes/legs/steps",
    ("plugins/hermes-agent/README.md", "routes/hermes.py"):
        "plugin-local module path in the plugin's own structure diagram",
    ("plugins/hermes-agent/plugin.json", "routes/hermes.py"):
        "plugin-relative module path loaded from the plugin folder",
    ("app/plugins/plugins.py", "routes/"):
        "current plugin-folder convention (a plugin's own routes/ directory), not the old root folder",
}


def _is_text(path: Path) -> bool:
    if path.name == "Dockerfile" or path.suffix in TEXT_SUFFIXES:
        return True
    return False


def _pinned_files():
    """Copies held byte for byte by a VENDORED.json (tests/test_hub.py checks the sums): their comments are not ours to edit."""
    pinned = set()
    for record in ROOT.glob("plugins/*/*/VENDORED.json"):
        for name in json.loads(record.read_text(encoding="utf-8"))["sha256"]:
            pinned.add(record.parent / name)
    return pinned


def _scan_files():
    pinned = _pinned_files()
    for top in SCAN_DIRS:
        base = ROOT / top
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in sorted(filenames):
                path = Path(dirpath) / name
                if _is_text(path) and path not in pinned:
                    yield path
    for path in EXTRA_FILES:
        if path.is_file():
            yield path


def _allowed(path: Path, token: str) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    if (rel, token) in ALLOWED:
        return True
    # plugin.json route module entries are relative to the plugin folder.
    if path.name == "plugin.json" and token.startswith("routes/"):
        return True
    # A plugin's own routes/... or services/... path is current layout.
    parts = path.relative_to(ROOT).parts
    if len(parts) >= 3 and parts[0] == "plugins":
        plugin_root = ROOT / "plugins" / parts[1]
        if token.startswith(("routes/", "services/")) and (plugin_root / token).exists():
            return True
    # A plugin container's own server.py sits beside its Dockerfile/code.
    if token == "server.py" and (path.parent / "server.py").is_file():
        return True
    # Full paths that exist in the current tree, e.g. plugins/x/container/server.py.
    if token.startswith("plugins/") and (ROOT / token).exists():
        return True
    return False


def _find_old_paths():
    hits = []
    for path in _scan_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "\0" in text:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            tokens = []
            for m in OLD_ROOT_PATH_RE.finditer(line):
                tok = m.group(1).rstrip(".,;:")
                tokens.append((tok, m.start(1)))
            for m in SERVER_PY_RE.finditer(line):
                tokens.append((m.group(1), m.start(1)))
            for m in APP_PY_RE.finditer(line):
                tokens.append((m.group(1), m.start(1)))
            for tok, _ in tokens:
                if _allowed(path, tok):
                    continue
                rel = path.relative_to(ROOT).as_posix()
                hits.append((rel, lineno, tok, line.strip()))
    return hits


def test_no_old_layout_paths_under_web_app_plugins():
    hits = _find_old_paths()
    if hits:
        shown = "\n".join(
            f"{rel}:{lineno}: {tok}  |  {line[:150]}"
            for rel, lineno, tok, line in hits[:25]
        )
        more = "" if len(hits) <= 25 else f"\n... and {len(hits) - 25} more"
        raise AssertionError(
            f"{len(hits)} old-layout path reference(s) remain:\n{shown}{more}"
        )


def test_terminal_verify_scripts_point_at_current_layout():
    verify = ROOT / "plugins" / "terminal" / "container" / "verify-image.sh"
    probe = ROOT / "plugins" / "terminal" / "container" / "verify_probe.py"
    vt = verify.read_text(encoding="utf-8")
    pt = probe.read_text(encoding="utf-8")

    assert "deploy/terminal-sandbox" not in vt
    assert "deploy/terminal-sandbox" not in pt
    assert "/app/server.py" not in vt
    assert "/app/server.py" not in pt
    assert "/app/plugins/terminal/socket_handler.py" in pt

    socket_handler = ROOT / "plugins" / "terminal" / "socket_handler.py"
    tree = ast.parse(socket_handler.read_text(encoding="utf-8"))
    assert any(
        isinstance(node, ast.FunctionDef) and node.name == "terminal_websocket"
        for node in tree.body
    ), "terminal_websocket must live in plugins/terminal/socket_handler.py"

    # Every /app/... path used by the proof must exist in this checkout.
    for name, text in (("verify-image.sh", vt), ("verify_probe.py", pt)):
        for m in re.finditer(r"/app/([A-Za-z0-9_./-]+)", text):
            rel = m.group(1).rstrip(".")
            if rel == "runtime" or rel.startswith("runtime/"):
                continue
            if rel.endswith(".probe"):
                rel = rel[: -len(".probe")]
            if rel in ("app", ""):
                continue
            assert (ROOT / rel).exists() or (ROOT / rel).is_dir(), (
                f"{name} references /app/{rel}, which does not exist in this repo"
            )

    # REPO= in the script must resolve to the repository root from its new home.
    m = re.search(r"^REPO=(.+)$", vt, re.M)
    assert m, "verify-image.sh has no REPO= assignment"
    expr = m.group(1).strip().replace("$0", str(verify))
    r = subprocess.run(
        ["bash", "-c", f"cd /tmp && printf '%s\\n' {expr}"],
        capture_output=True, text=True, timeout=30,
    )
    assert r.returncode == 0, r.stderr
    assert Path(r.stdout.strip()).resolve() == ROOT


def test_openclaw_bump_script_updates_current_pin_files(tmp_path):
    openclaw = tmp_path / "plugins" / "openclaw"
    (openclaw / "container").mkdir(parents=True)
    compat = tmp_path / "app" / "talk" / "gateways"
    compat.mkdir(parents=True)
    (openclaw / "compose.yml").write_text(
        "    args:\n        OPENCLAW_VERSION: ${OPENCLAW_VERSION:-2026.5.7}\n",
        encoding="utf-8",
    )
    (openclaw / "container" / "Dockerfile").write_text(
        "ARG OPENCLAW_VERSION=2026.5.7\nRUN pnpm add -g openclaw@${OPENCLAW_VERSION}\n",
        encoding="utf-8",
    )
    (compat / "compat.py").write_text(
        'OPENCLAW_TESTED_VERSION = "2026.5.7"\n',
        encoding="utf-8",
    )
    script = ROOT / "plugins" / "openclaw" / "bump-openclaw-version.sh"
    copied = openclaw / "bump-openclaw-version.sh"
    copied.write_text(script.read_text(encoding="utf-8"), encoding="utf-8")

    r = subprocess.run(
        ["bash", str(copied), "2099.1.2"],
        capture_output=True, text=True, timeout=30,
    )
    assert r.returncode == 0, r.stderr
    assert "OPENCLAW_VERSION:-2099.1.2" in (openclaw / "compose.yml").read_text(encoding="utf-8")
    assert "OPENCLAW_VERSION=2099.1.2" in (openclaw / "container" / "Dockerfile").read_text(encoding="utf-8")
    assert 'OPENCLAW_TESTED_VERSION = "2099.1.2"' in (compat / "compat.py").read_text(encoding="utf-8")


def test_update_manager_finds_custom_files_in_new_layout(tmp_path):
    from app.admin.update_manager import UpdateManager

    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "custom_routes.py").write_text("# custom\n", encoding="utf-8")
    route_dir = tmp_path / "plugins" / "my-plugin" / "routes"
    route_dir.mkdir(parents=True)
    (route_dir / "my_routes.py").write_text("# custom plugin route\n", encoding="utf-8")

    mgr = UpdateManager(tmp_path)
    mgr._git = lambda *args, **kwargs: SimpleNamespace(stdout="app/main.py\n", returncode=0)
    custom = mgr._detect_custom_routes([])
    assert "app/custom_routes.py" in custom
    assert "plugins/my-plugin/routes/my_routes.py" in custom
