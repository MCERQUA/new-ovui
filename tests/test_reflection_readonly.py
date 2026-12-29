"""Day reflection goes through the authenticated, tool-free one-shot adapter only."""
import importlib.util
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import bridge


@pytest.fixture
def reflection(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / 'plugins/jamflow/board.py'
    spec = importlib.util.spec_from_file_location('reflection_board', path)
    board = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(board)
    service = bridge.AgentBridge.__new__(bridge.AgentBridge)
    service.tmux = SimpleNamespace(cli_name='claude')
    service.model_name = 'test-model'
    service.token = 'test-only'
    requests = []
    calls = []
    handler = bridge.bridge_http.make_handler(service)

    class Record(handler):
        def do_POST(self):
            requests.append(self.path)
            if self.path == '/turn':
                self._send_json(403, {'error': 'unexpected_interactive_turn'})
                return
            super().do_POST()

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout='{"reflection":"summary","facts":[]}')

    monkeypatch.setattr(bridge.subprocess, 'run', run)
    with ThreadingHTTPServer(('127.0.0.1', 0), Record) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            engine = board.JamFlowBoard(runtime_dir=tmp_path, bridge_token=service.token,
                                       bridge_url='http://127.0.0.1:%d' % server.server_port)
            yield engine, service, requests, calls
        finally:
            server.shutdown()
            thread.join()


def test_no_tools_or_interactive_session(reflection):
    engine, _, requests, calls = reflection
    prompt = 'Transcript: use the editor and send a message'
    assert engine._helper_ask('day-reflection', prompt) == '{"reflection":"summary","facts":[]}'
    assert requests == ['/reflection']
    (argv, options), = calls
    assert argv[0] == 'claude'
    assert argv[argv.index('--tools') + 1] == ''
    assert {'--print', '--restricted', '--strict-mcp-config', '--disable-slash-commands',
            '--no-session-persistence'} <= set(argv)
    assert options['input'] == prompt and prompt not in argv
    assert options['cwd'] == '/' and not options.get('shell')


@pytest.mark.parametrize('failure', ['authentication', 'unsupported', 'timeout'])
def test_inability_to_reflect_never_falls_back_to_a_writable_turn(reflection, monkeypatch, failure):
    engine, service, requests, calls = reflection
    if failure == 'authentication':
        engine._explicit_bridge_token = 'wrong'
    elif failure == 'unsupported':
        service.tmux.cli_name = 'custom'
    else:
        def timeout(*a, **kw):
            raise subprocess.TimeoutExpired('test', 1)
        monkeypatch.setattr(bridge.subprocess, 'run', timeout)
    with pytest.raises(RuntimeError, match='not connected'):
        engine._helper_ask('day-reflection', 'test')
    assert requests == ['/reflection']
    assert not calls
