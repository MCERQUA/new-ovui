"""Agents, agent editor and framework screens: what their routes answer and what a save writes.

The real profile, admin and instruction blueprints over a profiles folder of the test's own.
"""
import json

import pytest
from flask import Flask

import app.admin.admin as _ovui_routes_admin
import app.talk.instructions as _ovui_routes_instructions
import app.people.profiles_routes as _ovui_routes_profiles
from app.people.profiles.manager import ProfileManager
from app.talk.gateway_manager import gateway_manager
from app.talk.gateways.base import GatewayBase

# A saved agent as one really looks (names changed): no context, features or ui, and vision null.
SAVED = {
    'id': 'front-desk', 'name': 'Front desk', 'description': 'Answers', 'system_prompt': 'Be kind.',
    'adapter': 'clawdbot',
    'adapter_config': {'sessionKey': 'voice-own-brain-1', 'agentId': None, 'gateway_id': 'own-brain'},
    'llm': {'provider': 'gateway', 'model': 'm', 'parameters': {'max_tokens': 256, 'temperature': 0.8},
            'queue': {'mode': 'steer'}},
    'voice': {'tts_provider': 'qwen3-mlx', 'voice_id': 'v1', 'speed': 1.1, 'fallback_provider': 'groq'},
    'stt': {'provider': 'deepgram', 'silence_timeout_ms': 3500, 'wake_words': ['wake up']},
    'vision': None,
}


class OwnBrain(GatewayBase):
    gateway_id = 'own-brain'

    def is_configured(self):
        return True


def build(tmp_path, monkeypatch, profiles=(SAVED,)):
    """The app and the folder its profiles are in. The first profile is the one answering."""
    folder = tmp_path / 'profiles'
    folder.mkdir()
    for p in profiles:
        (folder / f"{p['id']}.json").write_text(json.dumps(p, indent=4), encoding='utf-8')
    monkeypatch.setattr(ProfileManager, '_instance', ProfileManager(str(folder)))
    monkeypatch.setattr(_ovui_routes_profiles, '_active_profile_id', profiles[0]['id'])
    monkeypatch.setattr(_ovui_routes_profiles, '_ACTIVE_PROFILE_FILE', tmp_path / '.active-profile')
    monkeypatch.setattr(_ovui_routes_profiles, '_private_read_denied', lambda what: None)
    monkeypatch.setitem(gateway_manager._gateways, 'own-brain', OwnBrain())
    monkeypatch.setitem(getattr(gateway_manager, '_info', {}), 'own-brain',
                        {'name': 'Own brain', 'description': 'Our own.', 'source': 'plugin:own-brain'})
    files = tmp_path / 'instruction-files'     # never the real workspace or the app's own prompt
    files.mkdir()
    real_all_files = _ovui_routes_instructions._all_files

    def _tmp_all_files():
        found = real_all_files()
        for key, meta in found.items():
            meta['path'] = files / f'{key}.md'
        return found

    monkeypatch.setattr(_ovui_routes_instructions, '_all_files', _tmp_all_files)
    app = Flask(__name__)
    for bp in (_ovui_routes_profiles.profiles_bp, _ovui_routes_admin.admin_bp, _ovui_routes_instructions.instructions_bp):
        app.register_blueprint(bp)
    return app, folder


@pytest.fixture()
def box(tmp_path, monkeypatch):
    app, folder = build(tmp_path, monkeypatch)
    return app.test_client(), folder / 'front-desk.json'


def test_a_save_that_changes_nothing_leaves_the_file_alone(box):
    client, path = box
    before = path.read_bytes()
    assert client.put('/api/profiles/front-desk', json={'name': 'Front desk'}).status_code == 200
    assert path.read_bytes() == before


def test_a_save_writes_the_changed_field_and_no_default(box):
    client, path = box
    assert client.put('/api/profiles/front-desk', json={'name': 'Desk'}).status_code == 200
    assert json.loads(path.read_text()) == {**SAVED, 'name': 'Desk'}


def test_a_save_keeps_what_was_put_into_the_file_meanwhile(box):
    client, path = box
    path.write_text(json.dumps({**SAVED, 'description': 'Edited by hand'}))
    assert client.put('/api/profiles/front-desk', json={'name': 'Desk'}).status_code == 200
    assert json.loads(path.read_text())['description'] == 'Edited by hand'


def test_the_whole_saved_profile_is_given_out(box):
    client, path = box
    path.write_text(json.dumps({**SAVED, 'vision': {'model': 'seeing-1'}, 'features': {'memory': True}}))
    got = client.get('/api/profiles/front-desk').get_json()
    assert got['vision'] == {'model': 'seeing-1'} and got['features']['memory'] is True
    assert client.get('/api/profiles/active').get_json()['vision'] == {'model': 'seeing-1'}


def test_the_agent_said_to_answer_is_the_one_that_does(tmp_path, monkeypatch):
    default = {**SAVED, 'id': 'default', 'name': 'Default'}
    app, _ = build(tmp_path, monkeypatch, (default,))
    monkeypatch.setattr(_ovui_routes_profiles, '_active_profile_id', 'gone')
    assert app.test_client().get('/api/profiles').get_json()['active'] == 'default'


def test_the_frameworks_come_with_their_names_and_the_default(tmp_path, monkeypatch):
    lost = {**SAVED, 'id': 'lost', 'adapter_config': {'gateway_id': 'not-here'}}
    unset = {**SAVED, 'id': 'unset', 'adapter_config': {'gateway_id': None}}
    app, _ = build(tmp_path, monkeypatch, (SAVED, lost, unset))
    got = app.test_client().get('/api/admin/gateways').get_json()
    by_id = {g['id']: g for g in got['gateways']}
    assert got['default_gateway'] == 'tmux-agent' and got['active_gateway'] == 'own-brain'
    assert (by_id['own-brain']['name'], by_id['own-brain']['source']) == ('Own brain', 'plugin:own-brain')
    assert by_id['openclaw']['name'] == 'OpenClaw' and by_id['openclaw']['source'] == 'plugin:openclaw'
    assert by_id['tmux-agent']['profiles'] == ['unset']
    assert by_id['tmux-agent']['fallback_profiles'] == {'lost': 'not-here'}


def test_a_frameworks_own_files_say_whose_they_are(box, monkeypatch):
    client, _ = box
    monkeypatch.setattr(gateway_manager.get('openclaw'), 'is_configured', lambda: False, raising=False)
    files = {f['id']: f for f in client.get('/api/instructions').get_json()['files']}
    assert (files['soul']['framework'], files['soul']['framework_installed']) == ('openclaw', False)
    assert 'framework' not in files['voice-system-prompt']
