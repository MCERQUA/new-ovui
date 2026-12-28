"""The generic sudo installer names no agent framework.

Framework setup belongs to the plugin that provides that framework
(for example plugins/openclaw), not to install/server/setup-sudo.sh.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILT_SCRIPT = REPO_ROOT / "install" / "server" / "setup-sudo.sh"
SOURCE_SCRIPT = REPO_ROOT / 'install' / 'server' / 'setup-sudo.sh'

# Always forbidden, even if a plugin folder is missing from a partial checkout.
ALWAYS_FORBIDDEN = {
    "openclaw",
    "clawdbot",
    "hermes",
    "tmux-agent",
}

GENERIC_PLUGIN_WORDS = {"example", "gateway", "agent", "plugin"}


def _setup_sudo_script() -> Path:
    if BUILT_SCRIPT.is_file():
        return BUILT_SCRIPT
    assert SOURCE_SCRIPT.is_file(), "setup-sudo.sh not found in source or built layout"
    return SOURCE_SCRIPT


def _forbidden_framework_names() -> set[str]:
    names = set(ALWAYS_FORBIDDEN)
    for plugin_json in sorted((REPO_ROOT / "plugins").glob("*/plugin.json")):
        try:
            data = json.loads(plugin_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("provides") != "gateway":
            continue
        plugin_id = str(data.get("id") or "").strip().lower()
        if plugin_id:
            names.add(plugin_id)
            for part in plugin_id.split("-"):
                if len(part) >= 3 and part not in GENERIC_PLUGIN_WORDS:
                    names.add(part)
        plugin_name = str(data.get("name") or "").strip().lower()
        if plugin_name:
            first = re.findall(r"[a-z0-9]+", plugin_name)
            if first and len(first[0]) >= 3 and first[0] not in GENERIC_PLUGIN_WORDS:
                names.add(first[0])
    return names


def test_setup_sudo_names_no_framework() -> None:
    script = _setup_sudo_script()
    text = script.read_text(encoding="utf-8")
    lowered = text.lower()
    hits = sorted(
        name
        for name in _forbidden_framework_names()
        if re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", lowered)
    )
    assert hits == [], f"{script} still names framework(s): {hits}"
