"""
Instructions Blueprint — live agent instruction file editor.

GET  /api/instructions        → list available instruction files
GET  /api/instructions/<name> → read a file's content
PUT  /api/instructions/<name> → write new content to a file

Files live in prompts/ (app-level) and in folders add-ons register through the
instructions_folders hook.
Changes take effect on the next conversation request — no restart needed.
"""

import logging
from pathlib import Path
from flask import Blueprint, jsonify, request

logger = logging.getLogger(__name__)

instructions_bp = Blueprint('instructions', __name__)

# ── File registries ───────────────────────────────────────────────────────────

# App-level prompt files (relative to project root)
_APP_ROOT = Path(__file__).parent.parent.parent

APP_FILES = {
    'voice-system-prompt': {
        'path': _APP_ROOT / 'prompts' / 'voice-system-prompt.md',
        'label': 'Voice System Prompt',
        'description': 'Injected before every user message sent to the agent gateway. '
                       'Controls tone, formatting, and behaviour rules.',
        'scope': 'app',
        'hot_reload': True,
    },
}

def _all_files() -> dict:
    """App-level prompt files plus every add-on's instructions folder provider."""
    files = {key: dict(meta) for key, meta in APP_FILES.items()}
    try:
        from app.plugins.hooks import INSTRUCTIONS_FOLDERS
        from app.plugins.plugins import get_hook_providers
        providers = get_hook_providers(INSTRUCTIONS_FOLDERS)
    except Exception as exc:
        logger.warning('[instructions] add-on folders unavailable: %s', exc)
        providers = []
    for provider in providers:
        scope = provider.get('scope')
        if not scope or scope == 'app':
            continue
        folder = Path(str(provider.get('folder', '.'))).expanduser()
        gateway_id = provider.get('gateway_id') or scope
        installed = provider.get('installed')
        for file_id, meta in (provider.get('files') or {}).items():
            rel = Path(str(meta['path']))
            path = rel if rel.is_absolute() else folder / rel
            entry = {
                'path': path,
                'label': meta.get('label', file_id),
                'description': meta.get('description', ''),
                'scope': scope,
                'hot_reload': bool(meta.get('hot_reload', False)),
                '_gateway_id': gateway_id,
            }
            if callable(installed):
                entry['_installed'] = installed
            files[file_id] = entry
    return files


ALL_FILES = _all_files()

# ── Helpers ───────────────────────────────────────────────────────────────────

def _read_file(path: Path) -> tuple[str | None, str | None]:
    """Returns (content, error). error is None on success."""
    try:
        if not path.exists():
            return None, 'file_not_found'
        return path.read_text(encoding='utf-8'), None
    except Exception as e:
        logger.warning(f'[instructions] read {path}: {e}')
        return None, 'Read failed'


def _write_file(path: Path, content: str) -> str | None:
    """Returns error string or None on success."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return None
    except Exception as e:
        logger.warning(f'[instructions] write {path}: {e}')
        return 'Write failed'


def _framework_of(manager, meta: dict) -> dict:
    scope = meta.get('scope', 'app')
    if scope == 'app':
        return {}
    installed = meta.get('_installed')
    if callable(installed):
        try:
            flag = bool(installed())
        except Exception:
            flag = False
    else:
        gw = manager.get(meta.get('_gateway_id') or scope)
        flag = bool(gw and gw.is_configured())
    return {'framework': scope, 'framework_installed': flag}


# ── Routes ────────────────────────────────────────────────────────────────────

@instructions_bp.route('/api/instructions', methods=['GET'])
def list_instructions():
    """List all registered instruction files with metadata.

    A file of one framework's workspace names that framework and says whether it is set up here."""
    from app.talk.gateway_manager import gateway_manager
    files = _all_files()
    result = []
    for key, meta in files.items():
        content, err = _read_file(meta['path'])
        result.append({
            'id': key,
            'label': meta['label'],
            'description': meta['description'],
            'scope': meta['scope'],
            **_framework_of(gateway_manager, meta),
            'hot_reload': meta['hot_reload'],
            'exists': err != 'file_not_found',
            'error': err if err and err != 'file_not_found' else None,
            'size': len(content) if content else 0,
        })
    return jsonify({'files': result})


@instructions_bp.route('/api/instructions/<name>', methods=['GET'])
def get_instruction(name: str):
    """Read a single instruction file."""
    files = _all_files()
    if name not in files:
        return jsonify({'error': 'Unknown file', 'name': name}), 404

    meta = files[name]
    content, err = _read_file(meta['path'])

    if err == 'file_not_found':
        return jsonify({
            'id': name,
            'label': meta['label'],
            'scope': meta['scope'],
            'content': '',
            'exists': False,
        })

    if err:
        return jsonify({'error': err}), 500

    return jsonify({
        'id': name,
        'label': meta['label'],
        'scope': meta['scope'],
        'hot_reload': meta['hot_reload'],
        'content': content,
        'exists': True,
        'size': len(content),
    })


@instructions_bp.route('/api/instructions/<name>', methods=['PUT'])
def update_instruction(name: str):
    """Write new content to an instruction file."""
    files = _all_files()
    if name not in files:
        return jsonify({'error': 'Unknown file', 'name': name}), 404

    body = request.get_json(silent=True) or {}
    content = body.get('content')
    if content is None:
        return jsonify({'error': 'Missing content field'}), 400

    meta = files[name]
    err = _write_file(meta['path'], content)
    if err:
        return jsonify({'error': err}), 500

    logger.info(f'[instructions] updated {name} ({len(content)} chars)')
    return jsonify({
        'ok': True,
        'id': name,
        'size': len(content),
        'hot_reload': meta['hot_reload'],
        'message': 'Saved. Changes take effect on the next conversation.' if meta['hot_reload']
                   else 'Saved. Agent reads this file fresh each session.',
    })
