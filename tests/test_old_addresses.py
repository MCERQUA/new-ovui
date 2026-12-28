"""Pages people made themselves keep finding the app's files after the folders were put in order.

structure: keep old paths
"""
from flask import Flask

from app.files import old_addresses


def _client(root):
    app = Flask(__name__)
    done = old_addresses.register(app, root)

    @app.get('/web/<path:p>')
    def _web(p):
        return 'web:' + p

    return done, app.test_client()


def test_old_addresses_lead_to_the_new_ones(tmp_path):
    done, client = _client(tmp_path)
    assert done is True
    for old, new in (
        ('/src/face/mascot/jambot-mascot.glb?v=3', '/web/face/mascot/jambot-mascot.glb?v=3'),
        ('/src/app.js', '/web/main.js'),
        ('/src/admin.html', '/web/admin/index.html'),
        ('/src/providers/WebSpeechSTT.js', '/web/talk/WebSpeechSTT.js'),
        ('/static/icons/icon-192.png', '/web/static/icons/icon-192.png'),
        ('/static/emulators/jsdos/x.js', '/plugins/emulators/web/jsdos/x.js'),
    ):
        r = client.get(old)
        assert r.status_code == 302 and r.headers['Location'] == new
    assert client.get('/src/face/mascot/a.js', follow_redirects=True).data == b'web:face/mascot/a.js'


def test_nothing_else_is_touched(tmp_path):
    _, client = _client(tmp_path)
    assert client.get('/web/main.js').data == b'web:main.js'
    assert client.get('/sources/x').status_code == 404
    assert client.get('/src/').status_code == 404
    assert client.post('/src/app.js').status_code == 404
    # stays on this site, whatever comes behind the old address
    assert client.get('/src//evil.example/x').headers['Location'].startswith('/web/')


def test_without_the_move_it_does_nothing(tmp_path):
    (tmp_path / 'src').mkdir()
    done, client = _client(tmp_path)
    assert done is False
    assert client.get('/src/app.js').status_code == 404
