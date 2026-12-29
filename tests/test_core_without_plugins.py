"""The core starts and answers the same with or without the optional bundled plugins.

Covers the core-without-plugins work:
  * with every bundled plugin no recorded route (tests/routes_baseline.json) is lost
    or renamed; a new route needs no line there, a removed one takes its line out;
  * the app starts and serves the start page, the admin page and one conversation
    turn with HTTP 200 when music, images, social or voice-elevenlabs is absent,
    and when all four are absent.

Each case runs in its own Python process (settings are read at import time) from
a throwaway copy of the repository, with the optional plugin folders removed in
the copy. Runtime folders are redirected into the test's temp folder.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).resolve().parent / 'routes_baseline.json'
OPTIONAL_PLUGINS = ('music', 'images', 'social', 'voice-elevenlabs')

_CHILD_PRELUDE = r'''
import json
import os
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
tmp = Path(sys.argv[2])
os.chdir(str(tmp))
sys.path.insert(0, str(root))

import app.files.paths as paths

runtime = paths.RUNTIME_DIR
for name, value in list(vars(paths).items()):
    if name.isupper() and isinstance(value, (str, Path)):
        path = Path(value)
        if path == runtime or runtime in path.parents:
            moved = tmp / path.relative_to(runtime)
            setattr(paths, name, str(moved) if isinstance(value, str) else moved)
shutil.copytree(root / 'plugins', tmp / 'plugins', ignore=shutil.ignore_patterns('__pycache__'))
paths.PLUGIN_DIR = tmp / 'plugins'
for folder in ('uploads', 'canvas-pages', 'music', 'generated_music', 'faces', 'profiles', 'db', 'workspace'):
    (tmp / folder).mkdir(exist_ok=True)
os.environ['BIZ_DB_DIR'] = str(tmp / 'db')
os.environ['WORKSPACE_DIR'] = str(tmp / 'workspace')

import app.main as server
app = server.app
for limiter in app.extensions.get('limiter', ()):
    limiter.enabled = False
'''

_ROUTES_CHILD = _CHILD_PRELUDE + r'''
routes = sorted(
    [rule.rule, sorted(rule.methods - {'HEAD', 'OPTIONS'}), rule.endpoint]
    for rule in app.url_map.iter_rules()
)
print('ROUTES' + json.dumps(routes), flush=True)
os._exit(0)
'''

_STARTUP_CHILD = _CHILD_PRELUDE + r'''
import app.talk.conversation as conv

captured = []


class _ScriptedGateway:
    def is_configured(self):
        return True

    def get(self, gateway_id=None):
        return None

    def stream_to_queue(self, event_queue, message, session_key, captured_actions=None, **kw):
        captured.append(message)
        event_queue.put({'type': 'handshake', 'ms': 1})
        event_queue.put({'type': 'text_done', 'response': 'ok', 'actions': []})


conv.gateway_manager = _ScriptedGateway()
conv._connector_instructions = lambda: ''
conv._tts_generate_b64 = lambda text, **kw: 'QUJD'
conv.save_conversation_turn = lambda **kw: None
conv.log_conversation = lambda *a, **kw: None
conv.log_metrics = lambda m: None
conv._start_stream_offline_relay = lambda **kw: None

client = app.test_client(use_cookies=False)
result = {}
for name, path in (('start', '/'), ('admin', '/admin'), ('admin_page', '/web/admin/index.html')):
    answer = client.get(path)
    result[name] = answer.status_code
    answer.close()

answer = client.post(
    '/api/conversation?stream=1',
    json={'message': 'hello', 'session_id': 'core-without-plugins-1', 'tts_provider': 'groq'},
)
answer.get_data()
answer.close()
result['turn'] = answer.status_code
result['gateway_called'] = bool(captured)

import app.pages.icons as icons
import requests
icons.GEMINI_API_KEY = 'test-key'
sent = []
requests.post = lambda *a, **kw: sent.append(a)
try:
    icons._generate_icon_gemini('a house')
    result['icon'] = 'made'
except icons.IconGenerationError as e:
    result['icon'] = e.status
result['icon_sent'] = len(sent)
print('STARTUP' + json.dumps(result), flush=True)
os._exit(0)
'''


def _run_child(script: str, root: Path, tmp: Path, marker: str):
    env = os.environ.copy()
    existing = env.get('PYTHONPATH', '')
    env['PYTHONPATH'] = str(root) + (os.pathsep + existing if existing else '')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    work = tmp / 'work'
    work.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [sys.executable, '-c', script, str(root), str(tmp)],
            cwd=str(work), env=env, capture_output=True, text=True, timeout=240,
        )
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f'child did not finish in time; stdout tail:\n{(exc.stdout or "")[-2000:]}')
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith(marker)), None)
    if proc.returncode != 0 or line is None:
        pytest.fail(
            f'child failed (exit {proc.returncode})\n--- stdout tail ---\n'
            f'{proc.stdout[-3000:]}\n--- stderr tail ---\n{proc.stderr[-3000:]}'
        )
    return json.loads(line[len(marker):])


def _copy_repo(dest: Path):
    def ignore(directory, names):
        skipped = {'.git', 'runtime', 'tests', '__pycache__', '.pytest_cache', 'logs'}
        return [n for n in names if n in skipped or n.endswith('.pyc')]

    shutil.copytree(ROOT, dest, ignore=ignore)


def test_no_recorded_route_is_lost_with_all_plugins(tmp_path: Path):
    tmp = tmp_path / 'run'
    tmp.mkdir()
    actual = _run_child(_ROUTES_CHILD, ROOT, tmp, 'ROUTES')
    expected = json.loads(BASELINE.read_text())
    expected = sorted([rule, sorted(methods), endpoint] for rule, methods, endpoint in expected)

    actual_set = {json.dumps(item) for item in actual}
    expected_set = {json.dumps(item) for item in expected}
    missing = sorted(json.loads(item) for item in expected_set - actual_set)
    assert not missing, f'routes lost: {missing}'
    assert len(expected) > 600, 'the recorded list itself is broken'


@pytest.mark.parametrize(
    'absent',
    [
        pytest.param(('music',), id='without-music'),
        pytest.param(('images',), id='without-images'),
        pytest.param(('social',), id='without-social'),
        pytest.param(('voice-elevenlabs',), id='without-voice-elevenlabs'),
        pytest.param(OPTIONAL_PLUGINS, id='without-all-four'),
    ],
)
def test_core_starts_and_serves_pages_and_a_turn_without_optional_plugins(tmp_path: Path, absent):
    copy = tmp_path / 'repo'
    _copy_repo(copy)
    for plugin in absent:
        folder = copy / 'plugins' / plugin
        assert folder.is_dir(), f'expected a bundled plugin folder at {folder}'
        shutil.rmtree(folder)

    tmp = tmp_path / 'run'
    tmp.mkdir()
    result = _run_child(_STARTUP_CHILD, copy, tmp, 'STARTUP')
    assert result['start'] == 200
    assert result['admin'] == 200
    assert result['admin_page'] == 200
    assert result['turn'] == 200
    assert result['gateway_called'] is True
    # A paid picture needs the images add-on's guard: without it nothing is sent.
    assert result['icon'] == (503 if 'images' in absent else 403)
    assert result['icon_sent'] == 0
