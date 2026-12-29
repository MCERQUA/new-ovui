"""Save issue reports locally and offer optional forwarding to a disclosed origin."""

import json
import logging
import os
from datetime import datetime
from urllib.parse import urlsplit
from uuid import uuid4

import requests as http_requests
from flask import Blueprint, jsonify, request

from app.files.paths import RUNTIME_DIR

logger = logging.getLogger(__name__)

report_issue_bp = Blueprint('report_issue', __name__)

REPORTS_DIR = RUNTIME_DIR / 'issue-reports'


def _destination() -> tuple[str, str]:
    """Use the same URL parser as the sender. Only the origin is safe to display."""
    url = os.environ.get('ISSUE_REPORT_URL', '').strip()
    if url:
        try:
            prepared = http_requests.Request('POST', url).prepare()
            parsed = urlsplit(prepared.url)
            if parsed.scheme in ('http', 'https') and parsed.hostname and parsed.username is None:
                return url, f'{parsed.scheme}://{parsed.netloc}'
        except (ValueError, http_requests.RequestException):
            pass
    return '', ''


@report_issue_bp.get('/api/report-issue')
def report_destination():
    response = jsonify(destination=_destination()[1])
    response.cache_control.no_store = True
    return response


@report_issue_bp.route('/api/report-issue', methods=['POST'])
def submit_issue():
    data = request.get_json(force=True, silent=True) or {}

    issue_type = (data.get('type') or 'other').strip()[:50]
    description = (data.get('description') or '').strip()[:2000]
    context = data.get('context') or {}

    if not description:
        return jsonify({'error': 'Description required'}), 400

    now = datetime.now()
    report = {
        'ts': now.isoformat(),
        'type': issue_type,
        'description': description,
        'context': context,
        'ua': request.headers.get('User-Agent', ''),
    }

    # Keep the submitted type inside the report, never in the filesystem path.
    filename = f'{now:%Y-%m-%d_%H-%M-%S_%f}_{uuid4().hex}.json'
    try:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / filename).write_text(json.dumps(report, indent=2), encoding='utf-8')
    except OSError:
        logger.error('Failed to save issue report locally')
        return jsonify(error='Could not save the report on this server.'), 500

    message = 'Saved on this server only.'
    url, origin = _destination()
    # Older tabs and forms opened before an address change stay local.
    if origin and data.get('destination') == origin:
        try:
            response = http_requests.post(url, json=report, timeout=5, allow_redirects=False)
            delivered = 200 <= response.status_code < 300
        except http_requests.RequestException:
            delivered = False
        if delivered:
            message = f'Saved here and sent to {origin}.'
        else:
            message = f'Saved here. We could not confirm delivery to {origin}.'
    return jsonify(ok=True, saved=filename, message=message)


@report_issue_bp.route('/api/report-issues', methods=['GET'])
def list_issues():
    """Return last N issue reports, newest first."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(REPORTS_DIR.glob('*.json'), reverse=True)[:50]
    reports = []
    for f in files:
        try:
            reports.append(json.loads(f.read_text()))
        except Exception:
            pass
    return jsonify(reports)
