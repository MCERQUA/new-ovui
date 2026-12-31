"""Exercise real Authlib request construction with a local-only requests adapter."""
import json
from secrets import token_urlsafe
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from authlib.oauth2.rfc7636 import create_s256_code_challenge
from authlib.integrations.base_client.errors import OAuthError
from requests import Response
from requests.adapters import BaseAdapter

if __package__:
    from .trial import BASE, CALLBACK, EVENTS, SCOPE, CalendarTrial
else:
    from trial import BASE, CALLBACK, EVENTS, SCOPE, CalendarTrial


def response(status, **data):
    result = Response()
    result.status_code = status
    result._content = json.dumps(data).encode()
    return result


class Provider(BaseAdapter):
    def __init__(self):
        self.codes = {}
        self.refresh = {}
        self.access = {}
        self.renewals = 0

    def consent(self, url, owner, allow=True):
        query = parse_qs(urlsplit(url).query)
        self.validate(query, client_id='test-registration', redirect_uri=CALLBACK, scope=SCOPE,
                      code_challenge_method='S256', response_type='code', access_type='offline')
        reply = {'state': query['state'][0]}
        if allow:
            reply['code'] = token_urlsafe()
            self.codes[reply['code']] = owner, query['code_challenge'][0]
        else:
            reply['error'] = 'access_denied'
        return CALLBACK + '?' + urlencode(reply)

    @staticmethod
    def validate(values, **expected):
        if any(values.get(k) != [v] for k, v in expected.items()):
            raise AssertionError('Unexpected request fields')

    def send(self, request, **kwargs):
        if request.method == 'GET' and request.url == BASE + EVENTS:
            refresh = self.access.get(request.headers.get('Authorization'))
            if refresh not in self.refresh:
                return response(401)
            return response(200, items=[{'summary': self.refresh[refresh] + ' visit'}])
        if request.method != 'POST' or request.url not in (BASE + '/token', BASE + '/revoke'):
            raise AssertionError('Unexpected request')
        form = parse_qs(request.body)
        if request.url == BASE + '/revoke':
            self.refresh.pop(form['token'][0], None)
            return response(200)
        if form['grant_type'] == ['authorization_code']:
            self.validate(form, redirect_uri=CALLBACK)
            owner, challenge = self.codes.pop(form['code'][0])
            if create_s256_code_challenge(form['code_verifier'][0]) != challenge:
                return response(400, error='invalid_grant')
            refresh = token_urlsafe()
            self.refresh[refresh] = owner
        else:
            self.validate(form, grant_type='refresh_token')
            refresh = form['refresh_token'][0]
            if refresh not in self.refresh:
                return response(400, error='invalid_grant')
            self.renewals += 1
        access = token_urlsafe()
        self.access['Bearer ' + access] = refresh
        return response(200, access_token=access, refresh_token=refresh,
                        token_type='Bearer', scope=SCOPE, expires_in=3600)


class CalendarTest(unittest.TestCase):
    def setUp(self):
        self.provider = Provider()
        self.app = CalendarTrial(self.provider)

    def connect(self, owner):
        self.app.finish(owner, self.provider.consent(self.app.begin(owner), owner))

    def test_isolated_renewal_disconnect(self):
        self.connect('A')
        self.connect('B')
        self.assertEqual(self.app.events('A'), [{'summary': 'A visit'}])
        self.app.accounts['A'].token['expires_at'] = 1
        self.assertEqual(self.app.events('A'), [{'summary': 'A visit'}])
        self.assertEqual(self.provider.renewals, 1)
        former = self.app.accounts['A']
        self.app.disconnect('A')
        self.assertEqual(former.get(BASE + EVENTS).status_code, 401)
        with self.assertRaises(KeyError):
            self.app.events('A')
        self.assertEqual(self.app.events('B'), [{'summary': 'B visit'}])

    def test_cancel_pending_and_no_replacement(self):
        reply = self.provider.consent(self.app.begin('A'), 'A')
        self.app.disconnect('A')
        with self.assertRaises(KeyError):
            self.app.finish('A', reply)
        self.connect('A')
        with self.assertRaises(ValueError):
            self.app.begin('A')

    def test_wrong_callback(self):
        reply = self.provider.consent(self.app.begin('A'), 'A')
        with self.assertRaises(PermissionError):
            self.app.finish('A', reply.replace(CALLBACK, CALLBACK + '/other'))
        self.assertFalse(self.app.accounts)

    def test_denied(self):
        reply = self.provider.consent(self.app.begin('A'), 'A', False)
        with self.assertRaises(PermissionError):
            self.app.finish('A', reply)
        self.assertFalse(self.app.accounts)

    def test_wrong_account_and_replay(self):
        reply = self.provider.consent(self.app.begin('A'), 'A')
        self.app.begin('B')
        with self.assertRaises(PermissionError):
            self.app.finish('B', reply)
        self.app.finish('A', reply)
        with self.assertRaises(KeyError):
            self.app.finish('A', reply)
        self.assertNotIn('B', self.app.accounts)

    def test_swapped_code(self):
        reply = self.provider.consent(self.app.begin('A'), 'A')
        other = self.provider.consent(self.app.begin('B'), 'B')
        swapped = reply.split('&code=')[0] + '&code=' + other.split('&code=')[1]
        with self.assertRaises(OAuthError):
            self.app.finish('A', swapped)
        self.assertFalse(self.app.accounts)

    def test_revoked(self):
        self.connect('A')
        self.provider.refresh.clear()
        with self.assertRaises(PermissionError):
            self.app.events('A')
        self.app.accounts['A'].token['expires_at'] = 1
        with self.assertRaises(OAuthError):
            self.app.events('A')


if __name__ == '__main__':
    unittest.main()
