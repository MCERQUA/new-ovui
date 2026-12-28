"""
Workspace file browser — read-only access to the openclaw workspace directory.

GET /api/workspace/browse?path=<relative>   → directory listing (files + dirs)
GET /api/workspace/file?path=<relative>     → file content (text, 500 KB limit)
GET /api/workspace/raw?path=<relative>      → raw file (images, PDFs, etc.)
GET /api/workspace/tree?path=<relative>     → dirs only (for sidebar tree)
"""

import errno
import hashlib
import logging
import os
import stat
from pathlib import Path
from typing import Optional
from flask import Blueprint, jsonify, request, send_file
from app.files.paths import RUNTIME_DIR, WORKSPACE_STARTUP_BUDGET
from app.files.safe_open import (
    Anchored,
    UnsafePath,
    open_beneath,
    open_dir_beneath,
    read_beneath,
    scandir_beneath,
)  # no-follow I/O (agent-writable dirs)
from plugins.music.song_manager import (AUDIO_EXTENSIONS, NO_SAFE_RENAME, NoSafeRename,
                                   deleted_name, rename_no_replace)

logger = logging.getLogger(__name__)

workspace_bp = Blueprint('workspace', __name__)

WORKSPACE_DIR = Path(os.getenv('WORKSPACE_DIR', str(RUNTIME_DIR / 'workspace')))
_DEFAULT_WORKSPACE_DIR = WORKSPACE_DIR

_STARTUP_READ_MAX_BYTES = 2 * 1024 * 1024  # bounded safe read for budget measurement

# First-start workspace layout (docs/workspace.md). Created once; never overwritten.
WORKSPACE_SEED_DIRS = (
    'agent',
    'person',
    'knowledge',
    'knowledge/sources',
    'knowledge/pages',
    'projects',
    'notes',
    'work',
    'archive',
)

WORKSPACE_SEED_FILES = {
    'START.md': (
        '# Workspace start\n'
        '\n'
        'Read this file first. Keep START.md under 60 lines and keep startup files\n'
        '(START.md, agent/, person/ABOUT.md, knowledge/index.md) under 25,000 characters.\n'
        '\n'
        '## Where things live\n'
        '- `agent/` — who I am (`WHO-I-AM.md`), how I work (`HOW-I-WORK.md`), tools (`TOOLS.md`).\n'
        '- `person/` — who I help (`ABOUT.md`, `PEOPLE.md`).\n'
        '- `knowledge/` — wiki: open `knowledge/index.md` first, then only the page needed.\n'
        '  - `knowledge/RULES.md` — how pages are written.\n'
        '  - `knowledge/log.md` — additions and changes, newest last.\n'
        '  - `knowledge/sources/` — unchanged source material.\n'
        '  - `knowledge/pages/` — one subject per page, linked as `[[page]]`.\n'
        '- `projects/<name>/` — `README.md` (goal, state, next step) and project files.\n'
        '- `notes/YYYY/MM-DD.md` — daily notes written as things happen.\n'
        '- `work/` — work in progress now; empty when nothing is active.\n'
        '- `archive/` — put away; never read unless asked.\n'
        '\n'
        'Nothing else at the top level. A file that fits nowhere goes in `work/`.\n'
    ),
    'CLAUDE.md': 'Read START.md first.\n',
    'AGENTS.md': 'Read START.md first.\n',
    'agent/WHO-I-AM.md': (
        '# Who I am\n'
        '\n'
        '- Name:\n'
        '- Voice and manner:\n'
    ),
    'agent/HOW-I-WORK.md': (
        '# How I work\n'
        '\n'
        '- Keep answers clear, brief, and grounded in sources.\n'
        '- Record lasting facts in `knowledge/pages/` and update `knowledge/index.md` and `knowledge/log.md`.\n'
    ),
    'agent/TOOLS.md': (
        '# Tools\n'
        '\n'
        'List available tools here, one line each.\n'
    ),
    'person/ABOUT.md': (
        '# About the person\n'
        '\n'
        'Notes on who they are and how they like things done.\n'
    ),
    'person/PEOPLE.md': (
        '# People\n'
        '\n'
        'Names, roles, and helpful context.\n'
    ),
    'knowledge/RULES.md': (
        '# Knowledge rules\n'
        '\n'
        '- One subject per page under `knowledge/pages/`.\n'
        '- Start each page with `about`, `sources`, `checked` (YYYY-MM-DD), and `sure` (yes, likely, guess).\n'
        '- Link to other pages as `[[page]]` and say one thing once.\n'
        '- Keep unchanged raw material in `knowledge/sources/`.\n'
        '- Take in: update touched pages, `knowledge/index.md`, and `knowledge/log.md`.\n'
        '- Answer: open `knowledge/index.md` first, then the needed page, citing sources.\n'
        '- Check: review `knowledge/check-list.md` to fix stale pages, dead links, missing index entries, and unsourced claims.\n'
    ),
    'knowledge/index.md': (
        '# Knowledge index\n'
        '\n'
        'Every page: link, one line, and when it was last checked. Open this first, then only the page needed.\n'
    ),
    'knowledge/log.md': (
        '# Knowledge log\n'
        '\n'
        'Record what was added or changed, newest last.\n'
    ),
}


def _workspace_root(root: Optional[Path] = None) -> Path:
    """Resolve the active workspace root, respecting an explicit root, a monkeypatched
    WORKSPACE_DIR, or a runtime WORKSPACE_DIR environment variable."""
    if root is not None:
        return Path(root)
    if WORKSPACE_DIR != _DEFAULT_WORKSPACE_DIR:
        return Path(WORKSPACE_DIR)
    env_dir = os.getenv('WORKSPACE_DIR', '').strip()
    if env_dir:
        return Path(env_dir)
    return RUNTIME_DIR / 'workspace'


def ensure_workspace_seed(root: Optional[Path] = None) -> dict:
    """Create the first-start workspace layout once without ever overwriting existing files.

    Non-fatal if the target directory is unwritable or blocked by a non-directory.
    """
    base = _workspace_root(root)
    created_dirs: list[str] = []
    created_files: list[str] = []
    try:
        base.mkdir(parents=True, exist_ok=True)
        for rel_dir in WORKSPACE_SEED_DIRS:
            existed = (base / rel_dir).exists()
            dfd = open_dir_beneath(base, rel_dir, create=True)
            os.close(dfd)
            if not existed:
                created_dirs.append(rel_dir)

        for rel_file, content in WORKSPACE_SEED_FILES.items():
            try:
                fd = open_beneath(
                    base,
                    rel_file,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o644,
                    create_dirs=True,
                )
            except (FileExistsError, IsADirectoryError, UnsafePath):
                continue
            try:
                data = content.encode('utf-8')
                view = memoryview(data)
                while view:
                    n = os.write(fd, view)
                    view = view[n:]
            finally:
                os.close(fd)
            created_files.append(rel_file)
        return {
            'ok': True,
            'root': str(base),
            'created_dirs': created_dirs,
            'created_files': created_files,
        }
    except (OSError, UnsafePath) as exc:
        logger.warning('Workspace first-start seed skipped for %s (non-fatal): %s', base, exc)
        return {
            'ok': False,
            'root': str(base),
            'created_dirs': created_dirs,
            'created_files': created_files,
            'error': str(exc),
        }


def _safe_char_count(base: Path, rel: str) -> int:
    """Count characters in regular file base/rel without following symlinks."""
    try:
        raw = read_beneath(base, rel, max_bytes=_STARTUP_READ_MAX_BYTES)
        return len(raw.decode('utf-8', errors='replace'))
    except UnsafePath as exc:
        if exc.errno == errno.EFBIG:
            try:
                fd = open_beneath(base, rel)
                try:
                    return int(os.fstat(fd).st_size)
                finally:
                    os.close(fd)
            except (OSError, UnsafePath):
                return _STARTUP_READ_MAX_BYTES + 1
        return 0
    except OSError:
        return 0


def measure_workspace_startup_chars(root: Optional[Path] = None) -> tuple[int, dict[str, int]]:
    """Measure combined chars across START.md, agent/*.md, person/ABOUT.md, knowledge/index.md."""
    base = _workspace_root(root)
    counts: dict[str, int] = {}
    rels: list[str] = ['START.md']
    try:
        entries = scandir_beneath(base, 'agent')
        for name, st in sorted(entries, key=lambda item: item[0].lower()):
            if name.endswith('.md') and stat.S_ISREG(st.st_mode):
                rels.append(f'agent/{name}')
    except (OSError, UnsafePath):
        pass
    rels.extend(('person/ABOUT.md', 'knowledge/index.md'))

    total = 0
    for rel in rels:
        n = _safe_char_count(base, rel)
        if n > 0:
            counts[rel] = n
            total += n
    return total, counts


def workspace_startup_block(root: Optional[Path] = None) -> str:
    """Build the agent startup directive naming START.md and respecting the 25,000-char budget."""
    base = _workspace_root(root)
    ensure_workspace_seed(base)
    total, _ = measure_workspace_startup_chars(base)
    if total <= WORKSPACE_STARTUP_BUDGET:
        return (
            f'[WORKSPACE START: Read START.md first to see where everything lives. '
            f'Startup files (START.md, agent/, person/ABOUT.md, knowledge/index.md) '
            f'are ready ({total:,} / {WORKSPACE_STARTUP_BUDGET:,} chars). '
            f'Open knowledge/index.md before individual knowledge pages, and open '
            f'everything else only when needed.]'
        )
    return (
        f'[WORKSPACE START: Read START.md first. Startup files exceed the '
        f'{WORKSPACE_STARTUP_BUDGET:,}-character budget ({total:,} / '
        f'{WORKSPACE_STARTUP_BUDGET:,} chars) — read START.md only at startup '
        f'and trim START.md, agent/, person/ABOUT.md, or knowledge/index.md '
        f'back under {WORKSPACE_STARTUP_BUDGET:,} characters. Open other files '
        f'only when needed.]'
    )

MAX_FILE_SIZE = 500 * 1024  # 500 KB preview limit

TEXT_EXTENSIONS = {
    '.md', '.txt', '.json', '.csv', '.yaml', '.yml',
    '.html', '.js', '.ts', '.py', '.sh', '.toml', '.log',
    '.env', '.gitignore', '.sql', '.xml', '.ini', '.cfg',
    '.lock', '.rst', '.njk', '.jsx', '.tsx',
}

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.ico', '.bmp'}
MEDIA_EXTENSIONS = {'.mp3', '.wav', '.ogg', '.m4a', '.mp4', '.webm', '.mov', '.pdf'}
RAW_EXTENSIONS = IMAGE_EXTENSIONS | MEDIA_EXTENSIONS
MAX_RAW_SIZE = 20 * 1024 * 1024  # 20 MB limit for raw serving

HIDDEN_PREFIXES = {'.git', '__pycache__', 'node_modules', '.venv', 'venv'}

# Workspace-name → writable runtime path mapping
# workspace/Uploads/foo → RUNTIME_DIR/uploads/foo (writable)
# workspace/Agent/...   → read-only, no mapping
_WRITABLE_MAP = {
    'Agent':        RUNTIME_DIR / 'workspace' / 'Agent',
    'Uploads':      RUNTIME_DIR / 'uploads',
    'Canvas':       RUNTIME_DIR / 'canvas-pages',
    'Music':        RUNTIME_DIR / 'music',
    'AI-Music':     RUNTIME_DIR / 'generated_music',
    'Transcripts':  RUNTIME_DIR / 'transcripts',
    'Voice-Clones': RUNTIME_DIR / 'voice-clones',
    'Icons':        RUNTIME_DIR / 'icons',
}


# What the music folders hold: songs, sound effects, WAV conversions and music videos.
_SONG_ENDINGS = frozenset(AUDIO_EXTENSIONS) | {'.flac', '.aac', '.mp4', '.m4v', '.mov'}


def _is_song(target: Anchored) -> bool:
    """A media file, or a deleted one, inside one of the two music folders.

    Decided from the target that will really be written or renamed, never from the
    path as typed: "theme.mp3/." and "theme.mp3//" are that same file."""
    name = target.name.lower()
    if not (name.endswith('.deleted') or os.path.splitext(name)[1] in _SONG_ENDINGS):
        return False
    full = os.path.normpath(target.path)
    return any(full.startswith(os.path.normpath(str(_WRITABLE_MAP[area])) + os.sep)
               for area in ('Music', 'AI-Music'))


def _writable_path(rel: str):
    """Map a workspace-relative path to its writable runtime path, or None if read-only."""
    parts = rel.strip('/').split('/', 1)
    if not parts or not parts[0]:
        return None
    prefix = parts[0]
    base = _WRITABLE_MAP.get(prefix)
    if base is None:
        return None
    sub = parts[1] if len(parts) > 1 else ''
    target = (base / sub).resolve()
    # Safety: ensure it stays within the writable base
    try:
        inner = target.relative_to(base.resolve())
    except ValueError:
        return None
    # Voice-clone seam state (policy now; codes/consent/audit later) lives in
    # VOICE_CLONES_DIR/_seam and is admin-written, never edited through the
    # workspace file API (docs/jambot/ovu-voice-clone-seam-spec.md).
    if prefix == 'Voice-Clones' and inner.parts:
        from app.files.paths import VOICE_CLONE_SEAM_DIR
        if inner.parts[0] == VOICE_CLONE_SEAM_DIR.name:
            return None
    return target


def _ws(rel: str) -> Anchored:
    """WORKSPACE_DIR/<rel> for a no-follow walk. WORKSPACE_DIR's children are the
    mount points (Agent = the agent's own workspace, Uploads, Canvas, ...), whose
    content the agent writes; nothing below them is ever followed (review 2 of
    PR #597, H-C)."""
    return Anchored(WORKSPACE_DIR, rel.strip('/'))


def _writable_anchored(rel: str):
    """The writable target of `rel` as a no-follow Anchored path, or None (read-only/seam)."""
    if _writable_path(rel) is None:      # keeps the area map + seam rules in one place
        return None
    parts = rel.strip('/').split('/', 1)
    base = _WRITABLE_MAP[parts[0]]
    sub = parts[1] if len(parts) > 1 else ''
    try:
        return Anchored(base.parent, f'{base.name}/{sub}' if sub else base.name)
    except UnsafePath:
        return None


def _is_seam(p: Path) -> bool:
    """True if p is, or is inside, the voice-clone seam state dir.

    The seam dir (policy, codes, consent, audit, jobs, GPU bearer) is reachable two ways:
    VOICE_CLONES_DIR/_seam, and the read-only workspace bind WORKSPACE_DIR/Voice-Clones/_seam
    of the same host directory. It must be invisible to the workspace browser on BOTH, for READ
    as well as write: a tenant admin must not read the bearer or edit the audit trail that is
    supposed to be the independent instrument (independent review, 2026-11-07).
    """
    from app.files.paths import VOICE_CLONE_SEAM_DIR
    try:
        rp = p.resolve()
    except Exception:
        return True  # cannot tell -> treat as seam (fail closed)
    roots = (VOICE_CLONE_SEAM_DIR, WORKSPACE_DIR / 'Voice-Clones' / VOICE_CLONE_SEAM_DIR.name)
    for root in roots:
        try:
            rp.relative_to(root.resolve())
            return True
        except ValueError:
            continue
        except Exception:
            return True
    return False


def _resolve(rel: str):
    """Resolve relative path safely within WORKSPACE_DIR. Returns None on traversal
    and for anything inside the voice-clone seam dir (see _is_seam)."""
    try:
        p = (WORKSPACE_DIR / rel.lstrip('/')).resolve()
        p.relative_to(WORKSPACE_DIR.resolve())  # raises ValueError if outside
        if _is_seam(p):
            return None
        return p
    except (ValueError, Exception):
        return None


def _entry(item: Path, count_children: bool = True) -> dict:
    """Build a single directory entry dict."""
    try:
        st = item.stat()
    except (PermissionError, OSError):
        return {
            'name': item.name,
            'type': 'dir' if item.is_dir() else 'file',
            'size': 0,
            'modified': 0,
            'ext': '',
        }
    e = {
        'name': item.name,
        'type': 'dir' if item.is_dir() else 'file',
        'size': st.st_size if item.is_file() else 0,
        'modified': int(st.st_mtime),
        'ext': item.suffix.lower() if item.is_file() else '',
    }
    if item.is_dir() and count_children:
        try:
            children = [c for c in item.iterdir() if not c.name.startswith('.')]
            e['children'] = len(children)
        except PermissionError:
            e['children'] = 0
    return e


def _is_hidden(name: str) -> bool:
    return name.startswith('.') or name in HIDDEN_PREFIXES


@workspace_bp.route('/api/workspace/browse')
def browse():
    rel = request.args.get('path', '')
    target = _resolve(rel)

    if target is None:
        return jsonify({'error': 'Invalid path'}), 400

    if not WORKSPACE_DIR.exists():
        return jsonify({'path': '', 'entries': [], 'unavailable': True})

    if not target.exists():
        return jsonify({'error': 'Path not found'}), 404

    if not target.is_dir():
        return jsonify({'error': 'Not a directory'}), 400

    try:
        listed = {c.name for c in _ws(rel).iterdir()} if rel.strip('/') else None
    except (OSError, UnsafePath):
        return jsonify({'error': 'Path not found'}), 404
    try:
        entries = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if _is_hidden(item.name) or _is_seam(item) or item.is_symlink():
                continue   # symlinks are never followed or described
            if listed is not None and item.name not in listed:
                continue
            try:
                entries.append(_entry(item))
            except (PermissionError, OSError):
                continue
    except PermissionError:
        return jsonify({'error': 'Permission denied'}), 403

    try:
        rel_path = str(target.relative_to(WORKSPACE_DIR.resolve()))
        if rel_path == '.':
            rel_path = ''
    except ValueError:
        rel_path = ''

    return jsonify({'path': rel_path, 'entries': entries})


# Also served as /api/workspace/dirs, for the same reason as /read: routes/canvas.py answers /tree.
@workspace_bp.route('/api/workspace/dirs')
@workspace_bp.route('/api/workspace/tree')
def tree():
    """Return only directories for the sidebar tree (one level deep)."""
    rel = request.args.get('path', '')
    target = _resolve(rel)

    if not WORKSPACE_DIR.exists():
        return jsonify({'dirs': []})

    if target is None or not target.exists() or not target.is_dir():
        return jsonify({'dirs': []})

    # As browse does: nothing hidden on the way, and no symlink is followed or listed.
    if any(_is_hidden(part) for part in rel.split('/') if part):
        return jsonify({'dirs': []})
    try:
        if rel.strip('/'):
            _ws(rel).iterdir()   # refuses a symlink anywhere on the way
    except (OSError, UnsafePath):
        return jsonify({'dirs': []})

    try:
        dirs = []
        for item in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if (item.is_dir() and not item.is_symlink() and not _is_hidden(item.name)
                    and not _is_seam(item)):
                try:
                    rel_p = str(item.relative_to(WORKSPACE_DIR.resolve()))
                except ValueError:
                    continue
                # Check if this dir has subdirectories (for expand arrow)
                try:
                    has_subdirs = any(
                        c.is_dir() and not c.is_symlink() and not _is_hidden(c.name) and not _is_seam(c)
                        for c in item.iterdir()
                    )
                except PermissionError:
                    has_subdirs = False
                dirs.append({'name': item.name, 'path': rel_p, 'has_subdirs': has_subdirs})
        return jsonify({'dirs': dirs})
    except Exception:
        return jsonify({'dirs': []})


# Also served as /api/workspace/read: GET /api/workspace/file is answered by routes/canvas.py
# (the code workspace), so a caller that lists with /api/workspace/browse reads here to open
# the file from the same folder that list, save and delete use.
@workspace_bp.route('/api/workspace/read')
@workspace_bp.route('/api/workspace/file')
def read_file():
    rel = request.args.get('path', '')
    target = _resolve(rel)

    if target is None:
        return jsonify({'error': 'Invalid path'}), 400

    # What browse does not list is not opened either.
    if any(_is_hidden(part) for part in rel.split('/') if part) or not target.exists():
        return jsonify({'error': 'File not found'}), 404

    if target.is_dir():
        return jsonify({'error': 'Is a directory'}), 400

    size = target.stat().st_size
    ext = target.suffix.lower()

    if size > MAX_FILE_SIZE:
        return jsonify({
            'error': f'File too large for preview ({size // 1024} KB). Max is 500 KB.',
            'size': size,
            'too_large': True,
        })

    if ext not in TEXT_EXTENSIONS and ext != '':
        return jsonify({'error': 'Binary file — no preview available', 'binary': True})

    try:
        data = _ws(rel).read_bytes(max_bytes=MAX_FILE_SIZE)  # no-follow
        # Only text that survives a round trip is handed to an editor: replacing bad bytes
        # would damage the file on the next save.
        try:
            content = None if b'\0' in data else data.decode('utf-8')
        except UnicodeDecodeError:
            content = None
        if content is None:
            return jsonify({'error': 'Binary file or not UTF-8 text — no preview available', 'binary': True})
        return jsonify({
            'sha256': hashlib.sha256(data).hexdigest(),
            'path': rel,
            'name': target.name,
            'ext': ext,
            'size': size,
            'content': content,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@workspace_bp.after_request
def _raw_is_never_a_page(response):
    """/raw serves files the agent writes, from the app's own address. Opened directly, an HTML or
    SVG file would run with the signed-in admin's session; `sandbox` stops that. <img>, <audio> and
    <video> are unaffected. PDF is left out: the browser's PDF viewer does not run sandboxed."""
    if request.path == '/api/workspace/raw':
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if response.mimetype != 'application/pdf':
            response.headers['Content-Security-Policy'] = 'sandbox'
    return response


@workspace_bp.route('/api/workspace/raw')
def raw_file():
    """Serve a raw file (images, audio, video, PDF) with correct content-type."""
    rel = request.args.get('path', '')
    target = _resolve(rel)

    if target is None:
        return jsonify({'error': 'Invalid path'}), 400

    # What browse does not list is not opened either.
    if any(_is_hidden(part) for part in rel.split('/') if part) or not target.exists():
        return jsonify({'error': 'File not found'}), 404

    if target.is_dir():
        return jsonify({'error': 'Is a directory'}), 400

    size = target.stat().st_size
    if size > MAX_RAW_SIZE:
        return jsonify({'error': f'File too large ({size // (1024*1024)} MB). Max is 20 MB.'}), 413

    try:
        # NO-CACHE: workspace files are agent-edited continuously. See
        # docs/jambot/no-cache-policy.md.
        resp = _ws(rel).send(conditional=True)   # one no-follow open
        if resp is None:
            return jsonify({'error': 'File not found'}), 404
        resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        resp.headers['Pragma'] = 'no-cache'
        resp.headers['Expires'] = '0'
        return resp
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@workspace_bp.route('/api/workspace/mkdir', methods=['POST'])
def mkdir():
    """Create a new folder inside a writable workspace area."""
    import re
    data = request.get_json(silent=True) or {}
    rel = data.get('path', '').strip()
    if not rel:
        return jsonify({'error': 'Missing "path" field'}), 400

    target = _writable_path(rel)
    if target is None:
        return jsonify({'error': 'Cannot create folders here (read-only area)'}), 403

    # Validate the folder name (last component)
    folder_name = target.name
    if not folder_name or re.search(r'[<>:"|?*\\]', folder_name):
        return jsonify({'error': 'Invalid folder name'}), 400
    if folder_name.startswith('.'):
        return jsonify({'error': 'Folder names cannot start with a dot'}), 400

    if target.exists():
        return jsonify({'error': 'Already exists'}), 409

    try:
        _writable_anchored(rel).mkdir(parents=True, exist_ok=False)   # no-follow walk
        return jsonify({'path': rel, 'created': True})
    except PermissionError:
        return jsonify({'error': 'Permission denied'}), 403
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@workspace_bp.route('/api/workspace/file', methods=['PUT'])
def write_file():
    """Write content to a file in a writable workspace area."""
    rel = request.args.get('path', '')
    if not rel:
        return jsonify({'error': 'Missing path parameter'}), 400
    if '\x00' in rel:
        return jsonify({'error': 'That file name is not allowed'}), 400

    target = _writable_anchored(rel)
    if target is None:
        return jsonify({'error': 'Cannot write here (read-only area)'}), 403

    if target.is_dir():   # "Music/./" is the folder itself
        return jsonify({'error': 'That is a folder. Give a file name.'}), 400

    data = request.get_json(silent=True) or {}
    content = data.get('content')
    if content is None:
        return jsonify({'error': 'Missing content field'}), 400

    # A canvas page saved through the file explorer gets the same browser-storage rule as
    # POST /api/canvas/pages (services/canvas_storage_guard.py).
    if (rel.strip('/').split('/')[0] == 'Canvas' and isinstance(content, str)
            and target.name.lower().endswith(('.html', '.htm'))):
        from app.pages.canvas_storage_guard import find_browser_storage, rejection_payload
        _storage = find_browser_storage(content)
        if _storage:
            return jsonify(rejection_payload(_storage, target.name)), 422

    try:
        # A caller that says which text it started from (the sha256 given on read) is refused
        # when the file has changed since, e.g. the agent edited it. Without it, as before.
        base = data.get('base_sha256')
        if base:
            try:
                now = hashlib.sha256(target.read_bytes(max_bytes=MAX_FILE_SIZE)).hexdigest()
            except (OSError, ValueError) as exc:
                if isinstance(exc, UnsafePath) and exc.errno != errno.EFBIG:
                    raise    # a symlink on the way: refused below
                now = None   # gone, or grown past what could have been opened
            if now != base:
                return jsonify({'error': 'The file changed since you opened it. Nothing was saved. '
                                         'Copy your text, then open the file again.', 'changed': True}), 409
        if _is_song(target):
            # a song is never written over: a taken name gets the next free one
            from plugins.music.music import song_manager
            used = song_manager().add_file(target.root, target.rel,
                                           lambda out: out.write(content.encode()))
            # the path to hand back: the area as asked, then the folders really written to
            folders = target.rel.split('/')[1:-1]
            rel = '/'.join([rel.strip('/').split('/')[0], *folders, used])
        else:
            target.write_text(content, create_dirs=True)   # no-follow walk, creates parents
        return jsonify({'ok': True, 'path': rel, 'size': len(content),
                        'sha256': hashlib.sha256(content.encode()).hexdigest()})
    except NoSafeRename:
        return jsonify({'error': NO_SAFE_RENAME}), 409
    except UnsafePath:
        return jsonify({'error': 'Cannot write here (symlinked path)'}), 403
    except PermissionError:
        return jsonify({'error': 'Permission denied'}), 403
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@workspace_bp.route('/api/workspace/file', methods=['DELETE'])
def delete_file():
    """Archive a file in a writable workspace area (renames to .deleted)."""
    rel = request.args.get('path', '')
    if not rel:
        return jsonify({'error': 'Missing path parameter'}), 400
    if '\x00' in rel:
        return jsonify({'error': 'That file name is not allowed'}), 400

    target = _writable_anchored(rel)
    if target is None:
        return jsonify({'error': 'Cannot delete here (read-only area)'}), 403

    if not target.exists():
        return jsonify({'error': 'File not found'}), 404

    if target.is_dir():
        return jsonify({'error': 'Cannot delete directories'}), 400

    if _is_song(target) and target.name.lower().endswith('.deleted'):
        return jsonify({'error': 'This song is already deleted. It can be restored from the '
                                 'Deleted list in the music player.'}), 409

    try:
        # A rename that never replaces, so an earlier deleted file stays. A song always
        # gets a name of its own; other files keep "name.deleted" while that is free.
        parent = target.rel.rpartition('/')[0]
        dfd = open_dir_beneath(target.root, parent or None)   # parents pinned, nothing followed
        try:
            names = set(os.listdir(dfd))
            archived = f'{target.name}.deleted'
            if _is_song(target) or archived in names:
                archived = deleted_name(target.name, names.__contains__)
            rename_no_replace(dfd, target.name, archived)
        finally:
            os.close(dfd)
        return jsonify({'ok': True, 'archived': archived})
    except NoSafeRename:
        return jsonify({'error': NO_SAFE_RENAME}), 409
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@workspace_bp.route('/api/workspace/writable')
def check_writable():
    """Check if a workspace path is in a writable area."""
    rel = request.args.get('path', '')
    target = _writable_path(rel) if rel else None
    # Root is not writable, but top-level writable dirs are
    if not rel:
        return jsonify({'writable': False, 'writable_areas': list(_WRITABLE_MAP.keys())})
    return jsonify({'writable': target is not None, 'path': rel})
