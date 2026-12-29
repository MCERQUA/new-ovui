"""What a person's app writes while it runs (keys, voices, faces, uploads, talks) must never reach a commit."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WRITES = re.compile(r"""RUNTIME_DIR\s*/\s*['"]([^'"]+)['"]""")


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def _written_names():
    names = {"crm-config.json", "airadio-user-key", "a-name-nobody-thought-of.json"}
    for folder in ("app", "plugins"):
        for f in (ROOT / folder).rglob("*.py"):
            names.update(WRITES.findall(f.read_text(encoding="utf-8", errors="replace")))
    return sorted(names)


@pytest.fixture(autouse=True)
def _in_a_checkout():
    if _git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        pytest.skip("not a git checkout")


def test_everything_the_app_writes_is_ignored():
    names = _written_names()
    assert len(names) > 20, names
    open_ = [n for n in names if _git("check-ignore", "-q", "--no-index", f"runtime/{n}/x").returncode
             or _git("check-ignore", "-q", "--no-index", f"runtime/{n}").returncode]
    assert open_ == [], f"git would commit these from a person's install: {open_}"


def test_only_the_starter_workspace_ships():
    shipped = _git("ls-files", "runtime").stdout.split()
    assert shipped and all(p.startswith("runtime/workspace/") and p.endswith(".md") for p in shipped), shipped
