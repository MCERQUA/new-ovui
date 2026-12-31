"""Optional OAuth request builder. The vault still owns identities, state and tokens."""
import os

_CALENDAR_SCOPE = 'https://www.googleapis.com/auth/calendar.events.readonly'


def enabled(cred_id: str, oauth: dict) -> bool:
    """Limit the first rollout to two known PKCE profiles using form credentials."""
    if os.getenv('CONNECTORS_AUTHLIB') != '1':
        return False
    if not oauth.get('pkce') or oauth.get('token_auth', 'body') != 'body':
        return False
    if cred_id == 'github':
        return oauth.get('provider') == 'github'
    return (cred_id == 'google_calendar' and oauth.get('provider') == 'google'
            and oauth.get('scopes') == [_CALENDAR_SCOPE])


def _session(registration: dict):
    # Never share the session's token or cookies between requests or accounts.
    from authlib.integrations.requests_client import OAuth2Session

    return OAuth2Session(
        registration['client_id'], registration['client_secret'],
        redirect_uri=registration['redirect_uri'], code_challenge_method='S256',
        token_endpoint_auth_method='client_secret_post',
    )


def authorization_url(oauth: dict, registration: dict, state: str, verifier: str) -> str:
    with _session(registration) as client:
        url, _ = client.create_authorization_url(
            oauth['auth_url'], state=state, code_verifier=verifier,
            scope=oauth.get('scopes'), **oauth.get('extra_params', {}),
        )
        return url


def _require_success(response, **kwargs):
    # Reject redirects and error pages even if their body contains token fields.
    if response.status_code != 200:
        raise ValueError('Unexpected token endpoint status')


def token_request(oauth: dict, registration: dict, data: dict) -> dict:
    """Exchange a verified code or renew a grant. Never relay provider errors."""
    try:
        with _session(registration) as client:
            client.hooks['response'].append(_require_success)
            options = {'timeout': 15, 'allow_redirects': False,
                       'headers': {'Accept': 'application/json'}}
            if data['grant_type'] == 'refresh_token':
                token = client.refresh_token(oauth['token_url'],
                                             refresh_token=data['refresh_token'], **options)
            elif data['grant_type'] == 'authorization_code' and data.get('code_verifier'):
                token = client.fetch_token(
                    oauth['token_url'], grant_type='authorization_code',
                    code=data['code'], code_verifier=data['code_verifier'], **options,
                )
            else:
                raise ValueError('Invalid grant')
            if not isinstance(token.get('access_token'), str) or not token['access_token']:
                raise ValueError('Missing token')
            if oauth['provider'] == 'google':
                if token.get('scope') != _CALENDAR_SCOPE or not token.get('refresh_token'):
                    raise ValueError('Unexpected calendar grant')
            return dict(token)
    except Exception:
        # The existing callback and refresh paths display or log this message.
        return {'error': 'Connector authorization failed.'}
