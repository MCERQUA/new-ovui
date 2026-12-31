# Calendar sign-in trial

Run from the repository root in a separate test environment. The trial itself has no runtime registration.
The only dependency file to install is the test pin below. No server, secrets or live calendars are needed.

```sh
python3 -m venv /tmp/new-ovui-calendar-test
/tmp/new-ovui-calendar-test/bin/python -m pip install -r tests/calendar_trial/requirements.txt
/tmp/new-ovui-calendar-test/bin/python tests/calendar_trial/check_trial.py
```

Authlib 1.10.0 ([BSD-3-Clause](https://pypi.org/project/Authlib/1.10.0/)) builds the
authorization URL and token, renewal and revocation requests. A requests adapter
handles the reserved .invalid origin entirely in memory. No network adapter is
mounted. The fixture simulates two accounts, one distinct event each and a single
allowed resource operation, a GET on the primary calendar's events collection.
The callback URI is a test string. Nothing listens on port 18765.

This exercises consent, state and PKCE, renewal, refusal, revocation and local
disconnect. The harness supplies the authenticated account identity. It does
not verify a live provider, browser login, persistent token storage or a production
redirect. The test client uses no secret. A future web client needs its operator's
own registration and server-side credentials, separate from this simulation.
The [events scope](https://developers.google.com/workspace/calendar/api/v3/reference/events/list)
permits other calendars, so keep the primary-calendar path fixed in the client.

The app's [optional Authlib client](../../docs/reference/connector-packages.md) uses the
same package pin. Its vault route tests reuse this simulated provider. Run
`python3 -m pytest -q tests/test_connector_authlib.py` in the app test environment.
