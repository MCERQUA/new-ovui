"""Isolated OAuth client trial. Endpoints are deliberately non-routable."""
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlsplit

from authlib.integrations.requests_client import OAuth2Session

BASE = 'https://calendar.invalid'
CALLBACK = 'http://127.0.0.1:18765/oauth/google/callback'
SCOPE = 'https://www.googleapis.com/auth/calendar.events.readonly'
EVENTS = '/calendar/v3/calendars/primary/events'


class CalendarTrial:
    """One in-memory trial per test run. Account IDs come from the test harness."""

    def __init__(self, transport):
        self.transport = transport
        self.pending = {}
        self.accounts = {}

    def begin(self, account):
        if account in self.accounts:
            raise ValueError('Disconnect the existing account first')
        client = OAuth2Session('test-registration', scope=SCOPE, redirect_uri=CALLBACK,
                               token_endpoint_auth_method='none', code_challenge_method='S256')
        client.trust_env = False
        client.adapters.clear()
        client.mount(BASE + '/', self.transport)
        verifier = token_urlsafe(48)
        url, state = client.create_authorization_url(BASE + '/authorize', code_verifier=verifier,
                                                     access_type='offline', prompt='consent')
        self.pending[account] = client, state, verifier
        return url

    def finish(self, account, callback):
        client, state, verifier = self.pending.pop(account)
        params = parse_qs(urlsplit(callback).query)
        if (callback.partition('?')[0] != CALLBACK or '#' in callback or
                params.get('state') != [state] or 'error' in params or len(params.get('code', [])) != 1):
            raise PermissionError('Consent denied or callback mismatch')
        token = client.fetch_token(BASE + '/token', code=params['code'][0], code_verifier=verifier,
                                   grant_type='authorization_code')
        if token.get('scope') != SCOPE or not token.get('refresh_token'):
            raise PermissionError('Unexpected grant')
        self.accounts[account] = client

    def events(self, account):
        client = self.accounts[account]
        if client.token.is_expired(leeway=60):
            token = client.refresh_token(BASE + '/token')
            if token.get('scope') != SCOPE:
                self.disconnect(account)
                raise PermissionError('Unexpected renewal scope')
        response = client.get(BASE + EVENTS, allow_redirects=False)
        if response.status_code != 200:
            raise PermissionError('Calendar unavailable')
        return response.json()['items']

    def disconnect(self, account):
        self.pending.pop(account, None)
        client = self.accounts.pop(account, None)
        if client:
            response = client.revoke_token(BASE + '/revoke', token=client.token['refresh_token'],
                                           token_type_hint='refresh_token')
            response.raise_for_status()
