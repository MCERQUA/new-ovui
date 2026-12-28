"""Every repository path the server reads at runtime must be in the npm package.

The npm CLI builds its Docker image from the installed package, so a directory missing from
package.json "files" is missing from the image. default-faces/ was missing: on npm installs
GET /api/custom-faces/template answered 404 (app/pages/custom_faces.py reads
web/face/defaults/template.html). default-styles/ was missing too, so the built-in Canvas Style
presets (app/pages/canvas_styles.py reads default-styles/*.json) did not exist on npm installs.

Check 1 scans the server code for app-root-relative paths and needs nothing but Python.
Check 2 asks npm itself (`npm pack --dry-run`) and skips only when npm is absent (CI has it).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# APP_ROOT / "x", Path(__file__).parent.parent / 'x' (routes/*, services/*).
_REF_RE = re.compile(r"""(?:APP_ROOT|parent\.parent(?:\.parent)*)((?:\s*/\s*['"][^'"]+['"])+)""")
_PART_RE = re.compile(r"""['"]([^'"]+)['"]""")
# npm puts these in every package by itself.
_ALWAYS = {'package.json', 'README.md', 'LICENSE'}
# Written at runtime, never shipped.
_GENERATED = {'runtime'}


def _files_entries() -> list[str]:
    return json.loads((ROOT / 'package.json').read_text())['files']


def _shipped(rel: str) -> bool:
    for entry in _files_entries():
        if entry.startswith('!'):
            continue
        if entry.endswith('/') and rel.startswith(entry):
            return True
        if any(ch in entry for ch in '*?[') and fnmatch.fnmatch(rel, entry):
            return True
        if rel == entry or rel.startswith(entry.rstrip('/') + '/'):
            return True
    return False


def _runtime_refs() -> set[str]:
    """Every path below the root that program code names, as 'folder/folder/file'."""
    refs = set()
    for src in ROOT.rglob('*.py'):
        top = src.relative_to(ROOT).parts[0]
        if top in ('tests', 'tools', 'runtime', 'node_modules', 'venv', '.venv', 'scripts', 'archive'):
            continue
        for m in _REF_RE.finditer(src.read_text(encoding='utf-8')):
            path = '/'.join(_PART_RE.findall(m.group(1)))
            if path.split('/')[0] not in _GENERATED:
                refs.add(path)
    return refs


def _repo_files_under(top: str) -> list[str]:
    p = ROOT / top
    if p.is_file():
        return [top]
    out = []
    for dirpath, dirnames, filenames in os.walk(p):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        out += [str(Path(dirpath, f).relative_to(ROOT)) for f in filenames if not f.endswith('.pyc')]
    return out


def test_the_scan_finds_the_known_runtime_paths():
    # Guards the scanner itself: if the pattern stops matching, check 1 would pass vacuously.
    refs = _runtime_refs()
    for known in (ROOT / 'web' / 'start', ROOT / 'web' / 'face' / 'defaults', ROOT / 'app' / 'pages' / 'styles', ROOT / 'app' / 'talk' / 'prompts', ROOT / 'web' / 'static'):
        rel = known.relative_to(ROOT).as_posix()
        assert any(r == rel or r.startswith(rel + '/') for r in refs), (rel, sorted(refs))


def test_every_runtime_path_is_in_the_npm_package():
    missing = []
    for top in sorted(_runtime_refs()):
        files = _repo_files_under(top)
        if not files:
            continue
        if not any(f in _ALWAYS or _shipped(f) for f in files):
            missing.append(top)
    assert not missing, f'read at runtime but not in package.json "files": {missing}'


def test_face_template_and_style_presets_are_shipped():
    assert _shipped((ROOT / 'web' / 'face' / 'defaults' / 'template.html').relative_to(ROOT).as_posix())
    presets = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'app' / 'pages' / 'styles').glob('*.json'))
    assert presets, 'no style presets found in default-styles/'
    assert all(_shipped(n) for n in presets)


def test_npm_pack_includes_runtime_assets():
    npm = shutil.which('npm')
    if not npm:
        pytest.skip('npm not installed')
    proc = subprocess.run([npm, 'pack', '--dry-run', '--json', '--ignore-scripts'], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[-2000:]
    packed = {f['path'] for f in json.loads(proc.stdout)[0]['files']}
    assert 'web/face/defaults/template.html' in packed
    styles = (ROOT / 'app' / 'pages' / 'styles').relative_to(ROOT).as_posix() + '/'
    assert any(p.startswith(styles) and p.endswith('.json') for p in packed)
    assert 'agent/skills/suno-music/SKILL.md' in packed
    # without it the app keeps every installed ready-made page as the owner's own (services/default_pages.py)
    assert 'web/start/.shipped.json' in packed


def test_the_image_build_keeps_the_list_of_shipped_pages():
    assert (ROOT / 'web' / 'start' / '.shipped.json').is_file()
    ignored = [ln.strip() for ln in (ROOT / '.dockerignore').read_text().splitlines()
               if ln.strip() and not ln.startswith('#')]
    for rel in ('web/start', 'web/start/.shipped.json'):
        assert not any(fnmatch.fnmatch(rel, pat.rstrip('/')) for pat in ignored), rel
