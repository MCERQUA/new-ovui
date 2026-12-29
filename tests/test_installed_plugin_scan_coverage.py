"""The scanner must cover installed plugin modules as well as bundled plugins."""
import importlib.util
import os
import stat
from pathlib import Path

import pytest
from flask import Flask

# The R4-B2 probe on the wan-video-studio plugin was removed with the plugin (Wan Video
# dropped from the platform 2026-12-04; no tenant loads it any more). The scope test below
# still covers every plugin module a live tenant loads.


def test_guard_scope_covers_tenant_installed_plugin_modules():
    """Every plugin route module a live tenant loads must be in the scanned repo tree with
    the same bytes; otherwise tests/agent_io_scan.py never saw it. Host-only: skips unless
    OVU_CLIENTS_ROOT names a present clients root (CI, the container harness skip)."""
    import hashlib
    import json
    from app.files.paths import clients_root, platform_root
    clients = clients_root()
    if clients is None or not clients.is_dir():
        pytest.skip('no clients root here (OVU_CLIENTS_ROOT)')
    repo = Path(__file__).resolve().parent.parent
    retired = set()
    rf = (platform_root() / 'retired-tenants.txt') if platform_root() else None
    if rf is not None and rf.is_file():
        retired = {l.strip() for l in rf.read_text().splitlines() if l.strip() and not l.startswith('#')}
    unscanned = set()
    for pj in sorted(clients.glob('*/openvoiceui/plugins/*/plugin.json')):
        tenant, pdir = pj.relative_to(clients).parts[0], pj.parent
        if tenant in retired:
            continue
        for r in json.loads(pj.read_text()).get('routes', []):
            mod = pdir / (r.get('module') or '')
            if not mod.is_file():
                continue
            ref = repo / 'plugins' / pdir.name / r['module']
            h = hashlib.sha256(mod.read_bytes()).hexdigest()
            if not ref.is_file() or hashlib.sha256(ref.read_bytes()).hexdigest() != h:
                unscanned.add(f'{pdir.name}/{r["module"]}@{h[:8]}')
    assert not unscanned, ('in-process plugin code loaded by live tenants that the guard never '
                           f'scanned ({len(unscanned)}): {sorted(unscanned)}')
