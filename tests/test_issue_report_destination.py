"""The report form discloses where context goes before the user submits."""
import json
from unittest.mock import Mock
from flask import Flask
import pytest

from app.admin import report_issue as reports

PATH = '/api/report-issue'
ORIGIN = 'https://feedback.example.org:8443'
PAYLOAD = {'description': 'Missing audio', 'context': {'canvas_page': 'test.html'}}


@pytest.fixture
def form(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, 'REPORTS_DIR', tmp_path)
    monkeypatch.delenv('CLERK_PUBLISHABLE_KEY', raising=False)
    monkeypatch.delenv('ISSUE_REPORT_URL', raising=False)
    send = Mock(return_value=Mock(status_code=201))
    monkeypatch.setattr(reports.http_requests, 'post', send)
    app = Flask(__name__)
    app.register_blueprint(reports.report_issue_bp)
    return app.test_client(), send


@pytest.mark.parametrize('setting', [None, '  ', 'invalid', 'https://user@feedback.example.org/upload'])
def test_local_only_by_default_or_invalid(form, monkeypatch, tmp_path, setting):
    client, send = form
    if setting is not None:
        monkeypatch.setenv('ISSUE_REPORT_URL', setting)
    reply = client.post(PATH, json=PAYLOAD).get_json()
    send.assert_not_called()
    assert reply['message'] == 'Saved on this server only.'
    assert json.loads((tmp_path / reply['saved']).read_text())['context'] == PAYLOAD['context']
    assert client.get(PATH).get_json() == {'destination': ''}


@pytest.mark.parametrize('signin', ['', 'configured'])
def test_only_disclosed_origin_receives_report(form, monkeypatch, signin):
    client, send = form
    monkeypatch.setenv('CLERK_PUBLISHABLE_KEY', signin)
    endpoint = ORIGIN + '/private/inbox?channel=support'
    monkeypatch.setenv('ISSUE_REPORT_URL', endpoint)
    assert client.get(PATH).get_json() == {'destination': ORIGIN}
    reply = client.post(PATH, json={**PAYLOAD, 'destination': ORIGIN}).get_json()
    assert reply['saved'] and ORIGIN in reply['message']
    send.assert_called_once()
    assert send.call_args.args == (endpoint,)
    assert send.call_args.kwargs['json']['context'] == PAYLOAD['context']
    assert send.call_args.kwargs['allow_redirects'] is False


def test_changed_destination_and_old_tabs_keep_reports_local(form, monkeypatch):
    client, send = form
    monkeypatch.setenv('ISSUE_REPORT_URL', ORIGIN)
    for data in (PAYLOAD, {**PAYLOAD, 'destination': ORIGIN + '.other.example'}):
        assert 'only' in client.post(PATH, json=data).get_json()['message']
    send.assert_not_called()


def test_disk_failure_does_not_claim_success(form, tmp_path, monkeypatch):
    client, send = form
    bad = tmp_path / 'file'
    bad.touch()
    monkeypatch.setattr(reports, 'REPORTS_DIR', bad)
    response = client.post(PATH, json=PAYLOAD)
    assert response.status_code == 500 and response.get_json()['error']
    send.assert_not_called()


def test_redirect_is_not_delivery(form, monkeypatch):
    client, send = form
    monkeypatch.setenv('ISSUE_REPORT_URL', ORIGIN)
    send.return_value.status_code = 307
    reply = client.post(PATH, json={**PAYLOAD, 'destination': ORIGIN}).get_json()
    assert reply['saved'] and 'could not confirm delivery' in reply['message']
