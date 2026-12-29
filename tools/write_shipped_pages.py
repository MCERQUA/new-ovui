#!/usr/bin/env python3
"""Write web/start/.shipped.json: every version of each ready-made page the app has shipped.

The app replaces an installed page only when it is one of these versions, so that a page carrying its own
changes stays (app/pages/default_pages.py). Run this after changing a page and commit the list with it:

    python3 tools/write_shipped_pages.py

The versions come from the git history of default-pages/ and from the files as they are now. Entries
already in the list stay, so a shallow clone or a squashed merge never drops one. ``--check`` writes
nothing and exits 1 when the list lacks a version.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.pages.default_pages import SHIPPED_LIST, content_hash, ready_made_pages  # noqa: E402


def _git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(['git', '-C', str(root), *args], input=data, capture_output=True, check=True).stdout


def _current_pages(root: Path) -> list[Path]:
    return list(ready_made_pages(root / 'web' / 'start').values())


def _history(root: Path, names: set[str]) -> dict[str, set[str]]:
    """page name -> blob ids of every committed version of the page, in the pages folder or in an add-on's."""
    folder = (root / 'web' / 'start').relative_to(root)
    out = _git(root, 'log', '--full-history', '-m', '--no-renames', '--raw', '--no-abbrev', '--format=',
               'HEAD', '--', str(folder), 'plugins').decode('utf-8', 'replace')
    blobs: dict[str, set[str]] = {}
    for line in out.split('\n'):
        if not line.startswith(':') or '\t' not in line:
            continue
        meta, path = line.split('\t', 1)
        place, _, name = path.rpartition('/')
        if name not in names or not (place == folder.as_posix() or re.fullmatch(r'plugins/[^/]+/pages', place)):
            continue
        for blob in meta.split()[2:4]:
            if blob.strip('0'):
                blobs.setdefault(name, set()).add(blob)
    return blobs


def _contents(root: Path, blobs: list[str]) -> dict[str, bytes]:
    raw = _git(root, 'cat-file', '--batch', data=''.join(f'{b}\n' for b in blobs).encode())
    found, pos = {}, 0
    for blob in blobs:
        end = raw.index(b'\n', pos)
        header = raw[pos:end].split()
        pos = end + 1
        if header[1] == b'missing':
            continue
        size = int(header[2])
        found[blob] = raw[pos:pos + size]
        pos += size + 1
    return found


def shipped_versions(root: Path = ROOT) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(the list as it should be, the list as it is)."""
    listed = root / 'web' / 'start' / SHIPPED_LIST
    old = json.loads(listed.read_text(encoding='utf-8'))['pages'] if listed.is_file() else {}
    pages = {name: set(hashes) for name, hashes in old.items()}
    current = _current_pages(root)
    history = _history(root, {p.name for p in current})
    contents = _contents(root, sorted({b for blobs in history.values() for b in blobs}))
    for name, blobs in history.items():
        pages.setdefault(name, set()).update(content_hash(contents[b]) for b in blobs if b in contents)
    for page in current:
        pages.setdefault(page.name, set()).add(content_hash(page.read_bytes()))
    return {name: sorted(pages[name]) for name in sorted(pages)}, old


def page_owners(root: Path = ROOT) -> dict[str, str]:
    """page name -> the add-on whose folder it lies in. An owner stays listed when its folder is gone."""
    listed = root / 'web' / 'start' / SHIPPED_LIST
    owners = json.loads(listed.read_text(encoding='utf-8')).get('owners', {}) if listed.is_file() else {}
    for page in _current_pages(root):
        owners.pop(page.name, None)
        if page.parent.parent.parent.name == 'plugins':
            owners[page.name] = page.parent.parent.name
    return dict(sorted(owners.items()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--check', action='store_true', help='write nothing; exit 1 when a version is missing')
    args = parser.parse_args()
    new, old = shipped_versions()
    missing = {n: len(set(h) - set(old.get(n, ()))) for n, h in new.items() if set(h) - set(old.get(n, ()))}
    if args.check:
        for name, count in missing.items():
            print(f'{name}: {count} shipped version(s) not in the list')
        listed = json.loads((ROOT / 'web' / 'start' / SHIPPED_LIST).read_text(encoding='utf-8')).get('owners')
        if listed != page_owners():
            print('the list of add-on pages is not up to date')
        return 1 if missing or listed != page_owners() else 0
    (ROOT / 'web' / 'start' / SHIPPED_LIST).write_text(
        json.dumps({'owners': page_owners(), 'pages': new}, indent=1) + '\n', encoding='utf-8')
    print(f'{len(new)} pages, {sum(map(len, new.values()))} versions, {sum(missing.values())} added')
    if _git(ROOT, 'rev-parse', '--is-shallow-repository').strip() == b'true':
        print('note: this clone is shallow, older versions are only those already listed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
