"""Exercise the vault routes against the offline Calendar provider from the trial."""
import json
import secrets
from urllib.parse import parse_qs, urlsplit

import pytest
from requests.adapters import HTTPAdapter

from app.connect import authlib_oauth
from calendar_trial import check_trial as trial
from test_vault_connectors import FakeResp, _platform_on, _relay_on, client, env  # noqa: F401

CALENDAR = 'google_calendar'


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail('No network adapter should be called')

    monkeypatch.setattr(HTTPAdapter, 'send', refuse)


@pytest.mark.parametrize('switch', [None, '0', 'true', 'typo'])
def test_default_uses_existing_client(env, client, monkeypatch, switch):
    if switch is not None:
        monkeypatch.setenv('CONNECTORS_AUTHLIB', switch)
    _platform_on(env, 'github')
    monkeypatch.setattr(authlib_oauth, '_session', lambda *_: pytest.fail('Authlib used'))
    config = env.vault.get_catalog_credential('github')['oauth']
    env.http.on('POST', config['token_url'], FakeResp(body={'access_token': 'example'}))
    url = client.get('/api/vault/oauth/github/connect').get_json()['url']
    state = parse_qs(urlsplit(url).query)['state'][0]
    result = client.get('/api/vault/oauth/callback/github', query_string={'code': 'test', 'state': state})
    assert b'<h2>Connected</h2>' in result.data
    assert len(env.http.made('POST', config['token_url'])) == 1


def test_builtin_github_with_relay(env, client, monkeypatch):
    monkeypatch.setenv('CONNECTORS_AUTHLIB', '1')
    _platform_on(env, 'github')
    _relay_on(env)
    config = env.vault.get_catalog_credential('github')['oauth']
    url = client.get('/api/vault/oauth/github/connect').get_json()['url']
    query = parse_qs(urlsplit(url).query)
    state = query['state'][0]
    assert state.startswith('v1.')
    assert 'client_secret' not in query
    assert query['scope'] == [' '.join(config['scopes'])]
    assert query['code_challenge_method'] == ['S256']
    assert query['redirect_uri'][0].endswith('/api/vault/oauth/relay/github')
    posted = []

    def exchange(adapter, request, **kwargs):
        assert request.method == 'POST' and request.url == config['token_url']
        assert request.headers['Accept'] == 'application/json'
        assert kwargs['timeout'] == 15
        form = parse_qs(request.body)
        assert form['redirect_uri'] == query['redirect_uri']
        assert form['code_verifier'] and form['client_secret']
        posted.append(request.url)
        return trial.response(200, access_token='example')

    monkeypatch.setattr(HTTPAdapter, 'send', exchange)
    args = {'code': 'test', 'state': state}
    callback = '/api/vault/oauth/callback/github'
    assert b'Connection Failed' in client.get(callback, query_string={**args, 'state': state + 'x'}).data
    assert not posted
    assert b'<h2>Connected</h2>' in client.get(callback, query_string=args).data
    assert b'Connection Failed' in client.get(callback, query_string=args).data
    assert posted == [config['token_url']]


@pytest.fixture()
def calendar(env, monkeypatch):
    monkeypatch.setenv('CONNECTORS_AUTHLIB', '1')
    monkeypatch.setenv('GOOGLE_OAUTH_CLIENT_ID', 'test-registration')
    monkeypatch.setenv('GOOGLE_OAUTH_CLIENT_SECRET', secrets.token_urlsafe())
    entry = {'id': CALENDAR, 'name': 'Calendar', 'type': 'oauth2', 'oauth': {
        'provider': 'google', 'scopes': [trial.SCOPE], 'pkce': True,
        'auth_url': trial.BASE + '/authorize', 'token_url': trial.BASE + '/token',
        'extra_params': {'access_type': 'offline', 'prompt': 'consent'},
    }}
    env.vault._PLATFORM_CATALOG_PATH.write_text(json.dumps({'credentials': [entry]}))
    monkeypatch.setattr(env.vault, '_catalog_cache', None)
    monkeypatch.setattr(trial, 'CALLBACK', env.vault.oauth_redirect_uri(entry, 'test.invalid'))
    monkeypatch.setenv('DOMAIN', 'test.invalid')
    monkeypatch.delenv('JAMBOT_TENANT', raising=False)
    provider = trial.Provider()
    monkeypatch.setattr(HTTPAdapter, 'send', lambda self, request, **kw: provider.send(request, **kw))
    return provider


def test_calendar_renewal_and_isolation(env, client, monkeypatch, calendar):
    vault = env.vault
    for owner in ('owner1', 'owner2'):
        monkeypatch.setenv('VAULT_USERNAME', owner)
        url = client.get('/api/vault/oauth/google_calendar/connect').get_json()['url']
        callback = calendar.consent(url, owner)
        result = client.get('/api/vault/oauth/callback/google?' + urlsplit(callback).query)
        assert b'<h2>Connected</h2>' in result.data
        token = vault.get_fresh_oauth_token(owner, CALENDAR)
        assert calendar.refresh[calendar.access['Bearer ' + token]] == owner
        assert token.encode() not in vault._vault_oauth_path(owner, CALENDAR).read_bytes()
    saved = vault._read_oauth_token('owner1', CALENDAR)
    vault._write_oauth_token('owner1', CALENDAR, {**saved, 'expires_at': '2000-01-01T00:00:00+00:00'})
    renewed = vault.get_fresh_oauth_token('owner1', CALENDAR)
    assert renewed and renewed != saved['access_token'] and calendar.renewals == 1
    vault.disconnect_oauth('owner1', CALENDAR)
    assert vault.get_fresh_oauth_token('owner1', CALENDAR) is None
    assert vault.get_fresh_oauth_token('owner2', CALENDAR) == token


@pytest.mark.parametrize('status,scope', [(200, 'unexpected'), (307, trial.SCOPE), (400, trial.SCOPE)])
def test_bad_grants_never_reach_vault(env, client, calendar, monkeypatch, status, scope):
    monkeypatch.setenv('VAULT_USERNAME', 'owner1')
    url = client.get('/api/vault/oauth/google_calendar/connect').get_json()['url']
    callback = calendar.consent(url, 'owner1')
    monkeypatch.setattr(calendar, 'send', lambda *a, **kw: trial.response(
        status, access_token='private-input', refresh_token='private-input', scope=scope))
    result = client.get('/api/vault/oauth/callback/google?' + urlsplit(callback).query)
    assert b'Connector authorization failed.' in result.data
    assert b'private-input' not in result.data
    assert not env.vault._vault_oauth_path('owner1', CALENDAR).exists()


def test_unrelated_profiles_keep_existing_client(env, monkeypatch):
    monkeypatch.setenv('CONNECTORS_AUTHLIB', '1')
    for cred_id in ('supabase_connect', 'netlify_connect', 'google_analytics'):
        assert not authlib_oauth.enabled(cred_id, env.vault.get_catalog_credential(cred_id)['oauth'])
    assert not authlib_oauth.enabled(CALENDAR, {
        'provider': 'google', 'pkce': True, 'scopes': [trial.SCOPE, 'extra'],
    })


def test_calendar_denial_skips_token_request(env, client, calendar, monkeypatch):
    monkeypatch.setenv('VAULT_USERNAME', 'owner1')
    url = client.get('/api/vault/oauth/google_calendar/connect').get_json()['url']
    callback = calendar.consent(url, 'owner1', allow=False)
    monkeypatch.setattr(calendar, 'send', lambda *a, **kw: pytest.fail('Denial exchanged'))
    result = client.get('/api/vault/oauth/callback/google?' + urlsplit(callback).query)
    assert b'Connection Failed' in result.data
    assert not env.vault._vault_oauth_path('owner1', CALENDAR).exists()
