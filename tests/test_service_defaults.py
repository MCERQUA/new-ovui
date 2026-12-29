"""Only services started by the base Compose stack may be implicit destinations."""
import ast
from pathlib import Path
import re
import subprocess
from unittest.mock import Mock, patch

from flask import Flask
import yaml

ROOT = Path(__file__).resolve().parents[1]
SERVICES = set(yaml.safe_load((ROOT / 'compose.yml').read_text())['services'])
DOCKER = r'(?:host\.docker\.internal|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)'
URL = re.compile(r'\b(?:https?|wss?)://(' + DOCKER + r'|[a-z0-9_-]+)(?=[:/]|$)', re.I)


def destinations(source, python):
    if python:
        if not any(word in source for word in ('://', '172.', 'host.docker.internal', '_HOST', '_URL')):
            return
        tree = ast.parse(source)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or len(call.args) < 2:
                continue
            if not isinstance(call.func, ast.Attribute) or call.func.attr not in ('getenv', 'get'):
                continue
            key, value = call.args[:2]
            if not (isinstance(key, ast.Constant) and isinstance(value, ast.Constant)):
                continue
            if str(key.value).endswith(('_HOST', '_URL')) and isinstance(value.value, str):
                if re.fullmatch('[a-z0-9_-]+', value.value, re.I) and value.value.lower() not in SERVICES | {'localhost'}:
                    yield value.value
        docs = {getattr(node.body[0], 'value', None) for node in ast.walk(tree)
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and node.body and isinstance(node.body[0], ast.Expr)}
        strings = (node.value for node in ast.walk(tree) if node not in docs
                   and isinstance(node, ast.Constant) and isinstance(node.value, str))
    else:
        strings = source.splitlines()
    for text in strings:
        for host in URL.findall(text):
            if host != 'DOMAIN' and host.lower() not in SERVICES | {'localhost'}:
                yield host
        if match := re.fullmatch('(' + DOCKER + r')(?::\d+)?', text.strip()):
            yield match[1]


def test_no_private_service_defaults():
    env = '\n'.join(line for line in (ROOT / '.env.example').read_text().splitlines()
                    if not line.lstrip().startswith('#'))
    hits = [('.env.example', host) for host in destinations(env, False)]
    hits.extend(('compose.yml', host) for host in destinations((ROOT / 'compose.yml').read_text(), False))
    for name in subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0'):
        path = ROOT / name
        if not name.startswith(('app/', 'plugins/', 'web/', 'agent/')) or path.is_symlink():
            continue
        if 'tests' in path.parts or path.name.startswith('test_') or '.test.' in name:
            continue
        if path.suffix not in {'.py', '.js', '.mjs', '.ts', '.html', '.json', '.yaml', '.yml'}:
            continue
        if path.name == 'compose.yml':
            continue  # add-on stacks explicitly supply their own settings
        source = path.read_text()
        if path.suffix == '.json':
            # Form hints have no runtime destination.
            source = re.sub(r'"placeholder"\s*:\s*"[^"]*"', '', source)
        hits.extend((name, host) for host in destinations(source, path.suffix == '.py'))
    # Another change owns vault provisioning. Remove this entry with that fallback.
    assert hits == [('app/keys/vault.py', '172.17.0.1')], hits


def test_browser_offline(monkeypatch, tmp_path):
    from plugins.browser import browse
    from plugins.browser.socket_handler import browse_stream_websocket
    from app.people import auth

    monkeypatch.setattr(auth, '_CLERK_CONFIGURED', False)
    monkeypatch.setattr(browse, 'BROWSE_SERVICE_URL', '')
    monkeypatch.setattr(browse, '_MARKER', tmp_path / 'active')
    browse._MARKER.touch()
    app = Flask(__name__)
    app.register_blueprint(browse.browse_bp)
    with patch('requests.sessions.Session.request') as http, patch('websockets.connect') as connect:
        for rule in app.url_map.iter_rules():
            if rule.rule.startswith('/api/browse/'):
                response = app.test_client().open(rule.rule, method='POST' if 'POST' in rule.methods else 'GET')
                assert response.status_code == 503 and b'BROWSE_SERVICE_URL' in response.data
        assert browse.get_browse_state() is None
        ws = Mock()
        browse_stream_websocket(ws)
        assert 'BROWSE_SERVICE_URL' in ws.send.call_args.args[0]
        ws.close.assert_called_once()
        connect.assert_not_called()
        http.assert_not_called()


def test_upload_extraction_requires_an_address(monkeypatch, tmp_path):
    from app.files import static_files
    monkeypatch.setattr(static_files, 'UPLOADS_DIR', tmp_path)
    doc = tmp_path / 'hello.txt'
    doc.write_text('sample')
    monkeypatch.delenv('SKILL_RUNNER_URL', raising=False)
    with patch('requests.post') as post:
        assert static_files._call_skill_runner(doc, doc.name) is None
        post.assert_not_called()
        monkeypatch.setenv('SKILL_RUNNER_URL', 'https://extract.example/')
        post.return_value.json.return_value = {'text': 'hello'}
        assert static_files._call_skill_runner(doc, doc.name) == 'hello'
        assert post.call_args.args == ('https://extract.example/extract',)


def test_optional_gateway(monkeypatch):
    from app.pages import canvas
    monkeypatch.delenv('CLAWDBOT_GATEWAY_URL', raising=False)
    assert canvas._openclaw_ui_target('index.html') is None
    monkeypatch.setenv('CLAWDBOT_GATEWAY_URL', 'wss://control.example:9000/')
    assert canvas._openclaw_ui_target('index.html') == 'https://control.example:9000/openclaw-ui/index.html'


def test_guard_detects_planted_defaults(tmp_path):
    planted = tmp_path / 'adapter.py'
    planted.write_text('URL = os.getenv("API", "http://private-bridge:8600")\n'
                       'GATEWAY = "172.22.0.1:5200"\n'
                       'HOST = os.getenv("PLATFORM_HOST", "old-platform")\n'
                       'LOCAL = "http://openvoiceui:5001"\n')
    assert sorted(destinations(planted.read_text(), True)) == ['172.22.0.1', 'old-platform', 'private-bridge']
