"""Tests for _get_vision_model() in app/talk/vision.py (active-profile lookup).

Standalone: only work/ is visible. app/talk/vision.py imports app.files.paths and
app.gemini_config, which work/ does not carry, so they are stubbed in
sys.modules before the file is loaded (the stubs only serve the import; nothing
under test calls them), and their parent packages (app, app.people, app.files,
plugins.images) are registered with the work/ folder as their path, so the dotted
imports inside the file resolve. app/people/profiles/manager.py and
app/people/profiles_routes.py are git-tracked and real: they are loaded as-is.
The profile JSON files, the faces dir and the .active-profile file all point into
tmp_path, and no test touches a repo or server path.

The defaults are pinned by setting VISION_MODEL / VISION_MODEL_FALLBACK before the
module is loaded, so the expected defaults are literals, not whatever the host has.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

WORK = Path(__file__).resolve().parents[1]          # work/
VISION = WORK / "app" / "talk" / "vision.py"
MANAGER = WORK / "app" / "people" / "profiles" / "manager.py"
ROUTES = WORK / "app" / "people" / "profiles_routes.py"
STUB_NAME = "vision_active_profile_under_test"
DEFAULT_MODEL = "gemini-flash-latest"               # pinned by the fixture env
DEFAULT_PROVIDER = "google"                         # hardcoded in the file, no env


def _install_stubs(tmp_path: Path) -> None:
    """Stand-ins for the imports work/ does not carry, plus the parent packages they hang under."""
    # The dotted imports inside app/talk/vision.py resolve through the real folders,
    # so each parent package gets the work/ path it stands for.
    sys.path.insert(0, str(WORK.parent))
    for name, folder in (
        ("app", WORK.parent / "app"),
        ("app.people", WORK.parent / "app" / "people"),
        ("app.people.profiles", WORK.parent / "app" / "people" / "profiles"),
        ("app.files", WORK.parent / "app" / "files"),
        ("plugins", WORK.parent / "plugins"),
        ("plugins.images", WORK.parent / "plugins" / "images"),
    ):
        mod = types.ModuleType(name)
        mod.__path__ = [folder]
        sys.modules[name] = mod

    paths = types.ModuleType("app.files.paths")
    paths.KNOWN_FACES_DIR = tmp_path / "faces"      # written into tmp_path only
    paths.ACTIVE_PROFILE_FILE = tmp_path / ".active-profile"
    paths.clients_root = lambda: None
    paths.platform_root = lambda: None
    sys.modules["app.files.paths"] = paths

    guard = types.ModuleType("plugins.images.gemini_guard")
    guard.check_gemini_request = lambda url, payload: None
    guard.gemini_api_base = lambda: "https://generativelanguage.googleapis.com"
    sys.modules["plugins.images.gemini_guard"] = guard

    # app/talk/vision.py asks app.gemini_config, which in the app asks the images
    # plugin or falls back to the same defaults. Stand it in with the guard's answer.
    gemini_config = types.ModuleType("app.gemini_config")
    gemini_config.check_gemini_request = guard.check_gemini_request
    gemini_config.gemini_api_base = guard.gemini_api_base
    sys.modules["app.gemini_config"] = gemini_config


def _clear_stubs() -> None:
    """Drop every module this fixture registered, so no test shares one with the next."""
    for name in ("app.files.paths", "plugins.images.gemini_guard", "app.gemini_config", STUB_NAME,
                 "app.people.profiles.manager", "app.people.profiles_routes",
                 "app", "app.people", "app.people.profiles", "app.files",
                 "plugins", "plugins.images"):
        sys.modules.pop(name, None)
    sys.path.remove(str(WORK.parent))


def _load(name: str, path: Path):
    """Load a file under its dotted name, so the imports inside it resolve to it."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_profile(tmp_path: Path, profile_id: str, body: dict) -> None:
    """A profile file in tmp_path — written before the manager is built, so it is loaded."""
    (tmp_path / "profiles" / f"{profile_id}.json").write_text(
        json.dumps(body), encoding="utf-8")


@pytest.fixture
def stack(tmp_path, monkeypatch):
    """Load app/talk/vision.py and app/people/profiles_routes.py against tmp_path."""
    monkeypatch.setenv("VISION_MODEL", DEFAULT_MODEL)
    monkeypatch.setenv("VISION_MODEL_FALLBACK", "gemini-pro-latest")
    _install_stubs(tmp_path)
    (tmp_path / "profiles").mkdir(parents=True)

    pm = _load("app.people.profiles.manager", MANAGER)
    routes = _load("app.people.profiles_routes", ROUTES)
    mod = _load(STUB_NAME, VISION)

    yield {"mod": mod, "routes": routes, "pm": pm}
    _clear_stubs()


def _manager(stack, tmp_path: Path):
    """A ProfileManager over the tmp_path profile dir (never the cached singleton)."""
    return stack["pm"].ProfileManager(str(tmp_path / "profiles"))


def test_active_profile_vision_model_is_used(stack, tmp_path, monkeypatch):
    """A profile that sets vision.model and vision.provider: the pair the profile chose."""
    _write_profile(tmp_path, "a", {
        "id": "a", "name": "Ann", "description": "", "version": "1.0",
        "system_prompt": "", "adapter": "clawdbot",
        "vision": {"model": "glm-4.6v", "provider": "zai"},
    })
    mgr = _manager(stack, tmp_path)
    monkeypatch.setattr(stack["pm"], "get_profile_manager", lambda: mgr)
    monkeypatch.setattr(stack["routes"], "_active_profile_id", "a")

    got = stack["mod"]._get_vision_model()
    assert got == ("glm-4.6v", "zai"), (
        "the active profile's vision config was ignored — the defaults came back")


def test_profile_without_vision_block_gives_defaults(stack, tmp_path, monkeypatch):
    """A profile file with no vision block: the env defaults."""
    _write_profile(tmp_path, "b", {
        "id": "b", "name": "Bo", "description": "", "version": "1.0",
        "system_prompt": "", "adapter": "clawdbot",
    })
    mgr = _manager(stack, tmp_path)
    monkeypatch.setattr(stack["pm"], "get_profile_manager", lambda: mgr)
    monkeypatch.setattr(stack["routes"], "_active_profile_id", "b")

    got = stack["mod"]._get_vision_model()
    assert got == (DEFAULT_MODEL, DEFAULT_PROVIDER), (
        "a profile with no vision block must fall back to the defaults")


def test_unknown_active_id_gives_defaults(stack, tmp_path, monkeypatch):
    """An active id with no profile file: the defaults (get_profile finds nothing)."""
    _write_profile(tmp_path, "b", {"id": "b", "name": "Bo"})
    mgr = _manager(stack, tmp_path)
    monkeypatch.setattr(stack["pm"], "get_profile_manager", lambda: mgr)
    monkeypatch.setattr(stack["routes"], "_active_profile_id", "nope")

    got = stack["mod"]._get_vision_model()
    assert got == (DEFAULT_MODEL, DEFAULT_PROVIDER), (
        "an active id that is not a profile must fall back to the defaults")
