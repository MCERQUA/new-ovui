"""OpenClaw deep session reset route (moved out of core conversation blueprint).

POST /api/session/reset-openclaw — clears the OpenClaw session JSONL file for
the current voice session key, then bumps the voice session key so the next
request starts completely fresh. Registered as an add-on page route; the
endpoint name ``conversation.session_reset`` and path stay the same.
"""
from __future__ import annotations

import logging
from pathlib import Path

from flask import jsonify

logger = logging.getLogger(__name__)


def session_reset():
    """Clear the corrupted OpenClaw session state and return a fresh session key.

    Deep reset (opt-in): clears the OpenClaw session JSONL file so orphaned
    messages don't cascade, then bumps the voice session key so the next request
    starts completely fresh. The default /api/session/reset (app/main.py) handles
    the common soft/hard reset.
    """
    from app.talk.conversation import bump_voice_session, get_voice_session_key

    old_key = get_voice_session_key()
    # Find and clear the OpenClaw session file for the current session key
    try:
        sessions_dir = Path('/home/node/.openclaw/agents/openvoiceui/sessions')
        sessions_json = sessions_dir / 'sessions.json'
        if sessions_json.exists():
            import json as _json
            sessions_map = _json.loads(sessions_json.read_text())
            # The OpenClaw session key format is "agent:openvoiceui:<voice_key>"
            oclaw_key = f'agent:openvoiceui:{old_key}'
            session_info = sessions_map.get(oclaw_key, {})
            session_id = session_info.get('sessionId')
            if session_id:
                session_file = sessions_dir / f'{session_id}.jsonl'
                if session_file.exists():
                    _ts = __import__('datetime').datetime.utcnow().isoformat() + 'Z'
                    session_file.write_text('{"type":"session","version":3,"id":"' + session_id + '","timestamp":"' + _ts + '","cwd":"/home/node/.openclaw/workspace"}\n')
                    logger.info(f'### SESSION RESET: cleared openclaw session file {session_id}.jsonl')
    except Exception as e:
        logger.warning(f'### SESSION RESET: could not clear openclaw session file: {e}')
    new_key = bump_voice_session()
    return jsonify({'status': 'ok', 'old': old_key, 'new': new_key})


def bind_session_reset(app) -> None:
    """Install the OpenClaw deep-reset route on the Flask app (idempotent)."""
    endpoint = 'conversation.session_reset'
    if endpoint in app.view_functions:
        return
    app.add_url_rule('/api/session/reset-openclaw', endpoint=endpoint,
                     view_func=session_reset, methods=['POST'])
