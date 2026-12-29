"""Every bundled plugin folder ships a valid plugin.json and the loader loads them all.

The 11 plugin folders that had no manifest (emulators, hearing-parakeet, images,
music, skill-runner, social, voice-elevenlabs, voice-hume, voice-supertonic,
voice-xai, websites) now have one. This test makes sure no folder silently loses
its manifest again and that each manifest really loads through the plugin loader.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from flask import Flask
from flask_sock import Sock

ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = ROOT / "plugins"


def _plugin_folders():
    return sorted(
        p for p in PLUGINS_DIR.iterdir()
        if p.is_dir() and not p.name.startswith(".") and p.name != "__pycache__"
    )


def test_every_plugin_folder_has_a_valid_manifest():
    folders = _plugin_folders()
    assert folders, "no plugin folders found"
    problems = []
    for folder in folders:
        manifest_path = folder / "plugin.json"
        if not manifest_path.is_file():
            problems.append(f"{folder.name}: missing plugin.json")
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append(f"{folder.name}: unreadable plugin.json ({type(exc).__name__})")
            continue
        if not isinstance(manifest, dict):
            problems.append(f"{folder.name}: plugin.json is not an object")
            continue
        if manifest.get("id") != folder.name:
            problems.append(f"{folder.name}: id does not match folder name")
        for key in ("name", "version", "description"):
            value = manifest.get(key)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{folder.name}: missing {key}")
        for key in ("routes", "pages", "sockets", "faces", "profiles"):
            if key in manifest and not isinstance(manifest[key], list):
                problems.append(f"{folder.name}: {key} is not a list")
    assert problems == [], "Bad plugin manifests: " + "; ".join(problems)


def test_every_plugin_manifest_loads_through_the_loader(tmp_path, monkeypatch):
    import app.files.paths as file_paths
    import app.pages.canvas as canvas_mod
    import app.pages.canvas_storage_findings as findings_mod
    import app.plugins.plugins as pl

    folders = _plugin_folders()
    expected_ids = {p.name for p in folders}
    assert expected_ids, "no plugin folders found"

    pages_dir = tmp_path / "canvas-pages"
    pages_dir.mkdir()
    manifest_path = tmp_path / "canvas-manifest.json"
    monkeypatch.setattr(file_paths, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas_mod, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas_mod, "CANVAS_MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(canvas_mod, "_manifest_cache", {"data": None, "mtime": 0})
    monkeypatch.setattr(findings_mod, "STATE_DIR", tmp_path / "findings")

    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", ROOT / "plugins")
    monkeypatch.setattr(pl, "PLUGIN_DIR", tmp_path / "user-plugins")
    monkeypatch.setattr(pl, "_registry", {})
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "_plugins_loaded_roots", None)
    monkeypatch.setattr(pl, "_loaded_registry_id", None)

    app = Flask("test-all-plugin-manifests")
    app.config["TESTING"] = True
    sock = Sock(app)

    pl.load_app_hooks(app)
    pl.load_plugins(app, sock=sock, include_bundled=True)

    assert app.extensions.get("plugin_app_hooks_failed") == {}
    loaded = pl.get_loaded_plugin_ids()
    missing = sorted(expected_ids - loaded)
    assert missing == [], f"Plugin manifests the loader skipped: {missing}"
    for plugin_id in sorted(expected_ids):
        entry = pl.get_plugin(plugin_id)
        assert entry is not None, f"{plugin_id} not in registry"
        assert entry.get("_status") == "active", f"{plugin_id} not active"


def test_a_module_the_core_imports_is_named_in_full():
    """"x.py" makes the loader run the file again as a second module, with its own locks, queues and threads; the full
    name ("plugins.images.gemini_guard") gives it the module the core already runs. Core code now reaches optional
    plugins through app.plugins.services; the one remaining direct plugin import in core is the early Gemini guard."""
    core = set()
    for f in (ROOT / "app").rglob("*.py"):
        core.update(re.findall(r"(?:from |import |import_module\(')(plugins\.[\w-]+\.\w+)", f.read_text(encoding="utf-8")))
    assert "plugins.images.gemini_guard" in core
    route_modules = {
        f"plugins.{d.name}.{r['module'][:-3].replace('/', '.')}"
        for d in _plugin_folders()
        for r in json.loads((d / "plugin.json").read_text(encoding="utf-8")).get("routes", [])
        if r["module"].endswith(".py")
    }
    assert not (core & route_modules), f"core imports plugin route modules directly: {sorted(core & route_modules)}"
    for mod in sorted(core):
        parts = mod.split(".")
        assert len(parts) >= 3, f"core imports a plugin module by a short name: {mod}"
        path = PLUGINS_DIR / parts[1] / Path(*parts[2:]).with_suffix(".py")
        assert path.is_file(), f"core imports {mod} but {path} does not exist"


def test_every_file_a_manifest_names_is_there():
    """A plugin that only stands for a catalog entry says so ("from_catalog": true); every other one ships what it names."""
    gone = []
    for folder in _plugin_folders():
        manifest = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        if manifest.get("from_catalog"):
            continue
        named = [page.get("file") for page in manifest.get("pages", [])]
        named += [r["module"] for r in manifest.get("routes", []) + manifest.get("sockets", []) if r["module"].endswith(".py")]
        gone += [f"{folder.name}: {f}" for f in named if f and not (folder / f).is_file()]
    assert gone == []
