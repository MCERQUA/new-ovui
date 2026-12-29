"""
app/admin/admin.py — Admin API Blueprint (P2-T6)

Provides these groups of endpoints:

1. Gateway status — ping the active gateway (connect + disconnect)
   GET  /api/admin/gateway/status   — gateway health through the plugin hook

2. Plugin admin actions — list and run actions supplied by plugins
   GET  /api/admin/actions          — list available admin actions
   POST /api/admin/actions/<name>   — run one, signed-in admin only

3. Refactor Monitoring — read-only views of refactor-state/ files
   GET  /api/refactor/status        — playbook-state.json (all task statuses)
   GET  /api/refactor/activity      — last 50 entries from activity-log.jsonl
   GET  /api/refactor/metrics       — metrics.json
   POST /api/refactor/control       — pause / resume / skip a task
   GET  /api/server-stats           — CPU, RAM, disk, uptime (psutil)

4. Ready-made pages (platform admin only)
   GET  /api/admin/default-pages/kept — installed pages an update left alone

Ref: P2-T6 spec, ADR-005 (header versioning)
"""

import asyncio
import inspect
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psutil
from flask import Blueprint, Response, jsonify, request

logger = logging.getLogger(__name__)

admin_bp = Blueprint('admin', __name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).parent.parent.parent
REFACTOR_STATE_DIR = _PROJECT_ROOT / 'refactor-state'
PLAYBOOK_STATE_PATH = REFACTOR_STATE_DIR / 'playbook-state.json'
ACTIVITY_LOG_PATH = REFACTOR_STATE_DIR / 'activity-log.jsonl'
METRICS_PATH = REFACTOR_STATE_DIR / 'metrics.json'

# ---------------------------------------------------------------------------
# Gateway RPC hook
# ---------------------------------------------------------------------------
# A gateway plugin provides this hook through the plugin hook registry.
# Core never imports the add-on; without it the status route says it is not installed.

_NOT_INSTALLED = "this add-on is not installed"


def _rpc_hook():
    try:
        from app.plugins.plugins import get_hook
        return get_hook('admin_gateway_rpc')
    except Exception:
        return None


def _gateway_url() -> str:
    hook = _rpc_hook()
    if hook is not None and getattr(hook, 'GATEWAY_URL', None):
        return hook.GATEWAY_URL
    return os.getenv('AGENT_GATEWAY_URL', '')


def _rpc_gateway_id():
    hook = _rpc_hook()
    return getattr(hook, 'RPC_GATEWAY_ID', None) if hook is not None else None


def _allowed_rpc_methods():
    hook = _rpc_hook()
    return getattr(hook, 'ALLOWED_RPC_METHODS', frozenset()) if hook is not None else frozenset()


async def _gateway_rpc(method: str, params: dict, timeout: float = 10.0) -> dict:
    """Delegate one RPC call to the add-on's admin RPC hook."""
    hook = _rpc_hook()
    if hook is None:
        return {"ok": False, "error": _NOT_INSTALLED}
    return await hook.gateway_rpc(method, params, timeout)


def _run_rpc(method: str, params: dict, timeout: float = 10.0) -> dict:
    """Synchronous wrapper around _gateway_rpc for use in Flask routes."""
    try:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_gateway_rpc(method, params, timeout))
        finally:
            loop.close()
    except Exception as exc:
        logger.error("RPC error: %s", exc)
        return {"ok": False, "error": "Internal server error"}


# ---------------------------------------------------------------------------
# Auth check endpoint
# ---------------------------------------------------------------------------

@admin_bp.route('/api/auth/me', methods=['GET'])
def auth_me():
    """Return the current user's display name from the container environment."""
    username = os.getenv('JAMBOT_TENANT') or os.getenv('CLIENT_NAME') or 'User'
    return jsonify({'username': username})


@admin_bp.route('/api/auth/check', methods=['GET'])
def auth_check():
    """
    Check if the current Clerk session is on the allowed list.
    Called by the frontend after sign-in to determine whether to show the full UI
    or a waiting-list screen.

    Returns:
        200 {"allowed": true, "user_id": "..."}   — user is approved
        403 {"allowed": false, "user_id": "..."}   — signed in but not on allowlist
        401 {"allowed": false, "user_id": null}    — not signed in at all
    """
    try:
        from app.people.auth import get_token_from_request, verify_clerk_token
        token = get_token_from_request()
        if not token:
            return jsonify({'allowed': False, 'user_id': None, 'reason': 'not_signed_in'}), 401
        user_id = verify_clerk_token(token)
        if user_id:
            return jsonify({'allowed': True, 'user_id': user_id})
        # Token valid but user not in allowlist (verify_clerk_token returns None when blocked)
        return jsonify({'allowed': False, 'user_id': None, 'reason': 'not_on_allowlist'}), 403
    except Exception as exc:
        logger.error(f'auth_check error: {exc}')
        return jsonify({'allowed': False, 'user_id': None, 'reason': 'error'}), 500


# ---------------------------------------------------------------------------
# Plugin admin actions
# ---------------------------------------------------------------------------
# Only a signed-in admin may run one. Core checks that here; the add-on's
# handler never checks sign-in itself.

def _admin_action_auth_error():
    """Return (user_id, None) or (None, (response, status)) for a signed-in admin only."""
    from app.people import auth as _auth
    token = None
    user_id = None
    try:
        token = _auth.get_token_from_request()
        if token:
            user_id = _auth.verify_clerk_token(token)
    except Exception as exc:
        logger.warning("Admin action sign-in check failed: %s", exc)
        token = None
        user_id = None
    if not token or not user_id:
        return None, (jsonify({'error': 'Unauthorized', 'code': 'auth_required'}), 401)
    try:
        is_admin = bool(_auth.is_admin_user(user_id))
    except Exception as exc:
        logger.warning("Admin action admin check failed: %s", exc)
        is_admin = False
    if not is_admin:
        return None, (jsonify({'error': 'Admin access required', 'code': 'admin_required'}), 403)
    return user_id, None


def _invoke_admin_action(handler, payload):
    """Call a handler with the payload dict, or with no argument if it takes none."""
    try:
        signature = inspect.signature(handler)
    except (TypeError, ValueError):
        return handler(payload)
    try:
        signature.bind(payload)
    except TypeError:
        try:
            signature.bind()
        except TypeError:
            return handler(payload)
        return handler()
    return handler(payload)


def _admin_action_response(result):
    """Turn a handler result into a Flask response (None -> ok, dict/list -> JSON)."""
    if isinstance(result, Response):
        return result
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], int):
        body, status = result
        if isinstance(body, Response):
            return body, status
        if isinstance(body, (dict, list)):
            return jsonify(body), status
        return body, status
    if result is None:
        return jsonify({'ok': True})
    if isinstance(result, (dict, list)):
        return jsonify(result)
    return jsonify({'ok': True, 'result': result})


@admin_bp.route('/api/admin/actions', methods=['GET'])
def list_admin_actions():
    """List plugin admin actions (signed-in admin only)."""
    _user_id, error = _admin_action_auth_error()
    if error:
        return error
    from app.plugins.hooks import get_admin_actions
    actions = []
    for provider in get_admin_actions():
        item = {'name': provider['name']}
        if provider.get('description'):
            item['description'] = provider['description']
        actions.append(item)
    return jsonify({'actions': actions})


@admin_bp.route('/api/admin/actions/<name>', methods=['POST'])
def run_admin_action(name):
    """Run one plugin admin action (signed-in admin only)."""
    _user_id, error = _admin_action_auth_error()
    if error:
        return error
    from app.plugins.hooks import get_admin_action
    action = get_admin_action(name)
    if action is None:
        return jsonify({'ok': False, 'error': 'Unknown admin action'}), 404
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    elif not isinstance(payload, dict):
        return jsonify({'ok': False, 'error': 'Request body must be a JSON object'}), 400
    try:
        result = _invoke_admin_action(action['handler'], payload)
        if inspect.isawaitable(result):
            loop = asyncio.new_event_loop()
            try:
                result = loop.run_until_complete(result)
            finally:
                loop.close()
        return _admin_action_response(result)
    except Exception as exc:
        logger.exception("Admin action %r failed: %s", name, exc)
        return jsonify({'ok': False, 'error': 'Admin action failed'}), 500


# Gateway RPC proxy endpoints
# ---------------------------------------------------------------------------

@admin_bp.route('/api/admin/gateway/status', methods=['GET'])
def gateway_status():
    """
    Ping the Gateway — connect, handshake, disconnect.
    Returns 200 with {"connected": true} on success.
    """
    rpc_gateway = _rpc_gateway_id()
    active = _active_gateway_id()
    if active and active != rpc_gateway:
        from app.admin.health import _check_gateway
        check = _check_gateway()
        return jsonify({"connected": bool(check.healthy), "gateway": active, "rpc_gateway": rpc_gateway,
                        "message": check.message, "checked": (check.details or {}).get("checked")})
    if _rpc_hook() is None:
        return jsonify({"ok": False, "error": _NOT_INSTALLED}), 404
    which = {"gateway": rpc_gateway, "rpc_gateway": rpc_gateway}
    result = _run_rpc('ping', {}, timeout=8.0)
    # A 'ping' method may not exist on all gateways; what matters is whether
    # the handshake succeeded.  The helper returns ok=True if auth worked.
    if result['ok']:
        return jsonify({"connected": True, "gateway_url": _gateway_url(), **which})
    # If ping method not found but handshake worked the error will say so
    err = result.get('error', '')
    err_str = str(err).lower() if err else ''
    # The handshake succeeded (auth worked) if the gateway rejected ONLY the
    # ping method itself — either it is unknown/unsupported, or ping is scope-
    # restricted. Match those specific shapes, not any error that merely
    # contains the substring 'method'/'unknown' (which also matches genuine
    # failures like a malformed request or an "unknown error"). (WS-12)
    auth_ok = (
        'missing scope' in err_str
        or 'method not found' in err_str
        or 'unknown method' in err_str
        or 'no such method' in err_str
        or 'unsupported method' in err_str
        or 'not allowed' in err_str
    )
    return jsonify({
        "connected": auth_ok,
        "message": "Handshake OK (ping restricted)" if auth_ok else str(err or "Not connected"),
        "gateway_url": _gateway_url(),
        "detail": err,
        **which,
    }), 200


# ---------------------------------------------------------------------------
# Refactor monitoring endpoints (spec from P0-T2)
# ---------------------------------------------------------------------------

@admin_bp.route('/api/refactor/status', methods=['GET'])
def refactor_status():
    """
    Return the full playbook-state.json — all task statuses, phase gates, etc.
    Used by the refactor-dashboard canvas page.
    """
    if not PLAYBOOK_STATE_PATH.exists():
        return jsonify({"error": "playbook-state.json not found"}), 404
    try:
        data = json.loads(PLAYBOOK_STATE_PATH.read_text())
        return jsonify(data)
    except Exception as exc:
        logger.error(f"Failed to read playbook state: {exc}")
        return jsonify({"error": "Internal server error"}), 500


@admin_bp.route('/api/refactor/activity', methods=['GET'])
def refactor_activity():
    """
    Return the last 50 entries from activity-log.jsonl.
    Each line is a JSON object; newest entries are returned first.
    """
    if not ACTIVITY_LOG_PATH.exists():
        return jsonify([])
    try:
        lines = ACTIVITY_LOG_PATH.read_text().strip().splitlines()
        entries = []
        for line in reversed(lines[-200:]):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return jsonify(entries[:50])
    except Exception as exc:
        logger.error(f"Failed to read activity log: {exc}")
        return jsonify({"error": "Internal server error"}), 500


@admin_bp.route('/api/refactor/metrics', methods=['GET'])
def refactor_metrics():
    """Return metrics.json (line counts, test coverage, etc.)."""
    if not METRICS_PATH.exists():
        return jsonify({"error": "metrics.json not found"}), 404
    try:
        data = json.loads(METRICS_PATH.read_text())
        return jsonify(data)
    except Exception as exc:
        logger.error(f"Failed to read metrics: {exc}")
        return jsonify({"error": "Internal server error"}), 500


@admin_bp.route('/api/refactor/control', methods=['POST'])
def refactor_control():
    """
    Control the refactor automation.

    Request body:
        {"action": "pause"}          — set paused=true
        {"action": "resume"}         — set paused=false
        {"action": "skip", "task_id": "P2-T6"}  — mark task as skipped

    Response:
        {"ok": true, "state": <updated playbook state>}
    """
    if not PLAYBOOK_STATE_PATH.exists():
        return jsonify({"ok": False, "error": "playbook-state.json not found"}), 404

    data = request.get_json(silent=True) or {}
    action = data.get('action', '').strip()

    if action not in ('pause', 'resume', 'skip'):
        return jsonify({"ok": False, "error": "action must be pause|resume|skip"}), 400

    try:
        state = json.loads(PLAYBOOK_STATE_PATH.read_text())

        if action == 'pause':
            state['paused'] = True

        elif action == 'resume':
            state['paused'] = False

        elif action == 'skip':
            task_id = data.get('task_id', '').strip()
            if not task_id:
                return jsonify({"ok": False, "error": "task_id required for skip"}), 400
            if task_id not in state.get('tasks', {}):
                return jsonify({"ok": False, "error": f"Unknown task: {task_id}"}), 404
            state['tasks'][task_id]['status'] = 'skipped'
            state['tasks'][task_id]['completed_at'] = datetime.now(timezone.utc).isoformat()
            state['tasks'][task_id]['notes'] = (
                (state['tasks'][task_id].get('notes') or '') + ' [skipped via admin API]'
            ).strip()

        state['last_updated'] = datetime.now(timezone.utc).isoformat()

        # Atomic write
        tmp = PLAYBOOK_STATE_PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, indent=2))
        tmp.replace(PLAYBOOK_STATE_PATH)

        return jsonify({"ok": True, "state": state})

    except Exception as exc:
        logger.error(f"refactor control error: {exc}")
        return jsonify({"ok": False, "error": "Internal server error"}), 500


# ---------------------------------------------------------------------------
# Server stats endpoint
# ---------------------------------------------------------------------------

@admin_bp.route('/api/server-stats', methods=['GET'])
def server_stats():
    """
    VPS resource snapshot — CPU, RAM, disk, uptime, top processes.
    Polled by the refactor-dashboard canvas page every few seconds.
    """
    try:
        cpu = psutil.cpu_percent(interval=0.3)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        boot_dt = datetime.fromtimestamp(psutil.boot_time())
        up = datetime.now() - boot_dt
        days, rem = divmod(int(up.total_seconds()), 86400)
        hours, rem = divmod(rem, 3600)
        minutes = rem // 60
        uptime_str = (f"{days}d " if days else "") + f"{hours}h {minutes}m"

        # Top processes by CPU
        procs = []
        for p in sorted(
            psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent']),
            key=lambda x: x.info.get('cpu_percent') or 0,
            reverse=True,
        )[:8]:
            try:
                info = p.info
                if (info.get('cpu_percent') or 0) > 0:
                    procs.append({
                        'pid': info['pid'],
                        'name': info['name'],
                        'cpu': round(info['cpu_percent'], 1),
                        'mem': round(info.get('memory_percent') or 0, 1),
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        from app.talk.gateway_manager import gateway_manager
        gateways = gateway_manager.list_gateways()

        return jsonify({
            'cpu_percent': cpu,
            'gateways': gateways,
            'memory': {
                'used_gb': round(mem.used / 1024 ** 3, 2),
                'total_gb': round(mem.total / 1024 ** 3, 2),
                'percent': round(mem.percent, 1),
            },
            'disk': {
                'used_gb': round(disk.used / 1024 ** 3, 1),
                'free_gb': round(disk.free / 1024 ** 3, 1),
                'total_gb': round(disk.total / 1024 ** 3, 1),
                'percent': round(disk.percent, 1),
            },
            'uptime': uptime_str,
            'top_processes': procs[:5],
            'timestamp': datetime.now(timezone.utc).isoformat(),
        })

    except Exception as exc:
        logger.error(f"server-stats error: {exc}")
        return jsonify({"error": "Internal server error"}), 500


def _within_hours(stamp, hours) -> bool:
    try:
        when = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).total_seconds() <= hours * 3600


# ---------------------------------------------------------------------------
# GET /api/admin/clients — list all clients with status
# ---------------------------------------------------------------------------

@admin_bp.route('/api/admin/clients', methods=['GET'])
def list_clients():
    """Scan OVU_CLIENTS_ROOT for all client directories and report status."""
    from app.files.paths import RUNTIME_DIR, clients_root
    clients_dir = clients_root()
    if clients_dir is None or not clients_dir.is_dir():
        return jsonify({"clients": [], "error": "No clients root configured (OVU_CLIENTS_ROOT)"})

    skip = {'.pnpm-store', 'lost+found'}
    clients = []

    for entry in sorted(clients_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith('.') or entry.name in skip:
            continue

        username = entry.name
        # The address the client's own compose settings name; none is guessed.
        domain = None
        try:
            for line in (entry / 'compose' / '.env').read_text().splitlines():
                if line.startswith('DOMAIN='):
                    value = line.split('=', 1)[1].strip().strip('"\'')
                    domain = value if value and all(c.isalnum() or c in '.-' for c in value) else None
        except (OSError, UnicodeDecodeError):
            pass
        client = {"username": username, "domain": domain}

        # Read host port from docker-compose.yml (format: "5003:5001")
        compose_file = entry / 'compose' / 'compose.yml'
        port = None
        if compose_file.exists():
            try:
                import re
                content = compose_file.read_text()
                m = re.search(r'"(\d+):5001"', content)
                if m:
                    port = m.group(1)
            except Exception:
                pass
        client['port'] = port

        # Check monitoring events for last activity
        events_file = RUNTIME_DIR / 'monitoring-events' / f'{username}.jsonl'
        last_activity = None
        ovu_status = 'unknown'
        oc_status = 'unknown'
        if events_file.exists():
            try:
                # Read last few lines
                lines = events_file.read_text().strip().split('\n')
                for line in reversed(lines[-20:]):
                    try:
                        evt = json.loads(line)
                        if not last_activity:
                            last_activity = evt.get('ts', '')
                        # A log says what happened, not what runs now: only a sign from the last
                        # two hours counts, and silence is "unknown", never "stopped".
                        if not _within_hours(evt.get('ts'), 2):
                            continue
                        etype = evt.get('type', '')
                        if etype == 'startup' and evt.get('source') == 'ovu':
                            ovu_status = 'running'
                        elif etype in ('claw_listening', 'claw_health_monitor'):
                            oc_status = 'running'
                    except json.JSONDecodeError:
                        continue
            except Exception:
                pass

        client['ovu_status'] = ovu_status
        client['agent_status'] = oc_status
        client['last_activity'] = last_activity

        clients.append(client)

    return jsonify({"clients": clients})


# ---------------------------------------------------------------------------
# Agent Framework — gateway list + generic configure dispatch (WO-2.2)
# ---------------------------------------------------------------------------

def _active_gateway_id() -> str | None:
    """The gateway_id of the active profile (adapter_config.gateway_id).

    Returns the default framework when unset, None if profiles can't be read.
    """
    from app.talk.gateway_manager import DEFAULT_GATEWAY_ID
    try:
        from app.people.profiles.manager import get_profile_manager
        import app.people.profiles_routes as _profiles_mod
        mgr = get_profile_manager()
        active_id = getattr(_profiles_mod, '_active_profile_id', None)
        prof = mgr.get_profile(active_id)  # get_profile(None) → default
        if prof is not None:
            return (prof.adapter_config or {}).get('gateway_id') or DEFAULT_GATEWAY_ID
    except Exception as exc:
        logger.debug("active gateway lookup failed: %s", exc)
    return None


def _profiles_by_gateway() -> dict:
    """Map gateway_id -> list of profile ids that select it (adapter_config)."""
    from app.talk.gateway_manager import DEFAULT_GATEWAY_ID
    out: dict[str, list] = {}
    try:
        from app.people.profiles.manager import get_profile_manager
        mgr = get_profile_manager()
        for p in mgr.list_profiles():
            # list_profiles() returns dicts (see manager.to summary) — be tolerant.
            pid = p.get('id') if isinstance(p, dict) else getattr(p, 'id', None)
            adapter = (p.get('adapter_config') if isinstance(p, dict)
                       else getattr(p, 'adapter_config', {})) or {}
            gid = adapter.get('gateway_id') or DEFAULT_GATEWAY_ID
            if pid:
                out.setdefault(gid, []).append(pid)
    except Exception as exc:
        logger.debug("profiles-by-gateway lookup failed: %s", exc)
    return out


@admin_bp.route('/api/admin/gateways', methods=['GET'])
def admin_gateways():
    """List every registered gateway with the WO-2.1 rich contract + which
    profiles select it + the active gateway. Powers the Agent Framework tab."""
    from app.talk.gateway_manager import gateway_manager, DEFAULT_GATEWAY_ID
    gateways = gateway_manager.list_gateways(rich=True)
    by_gateway = _profiles_by_gateway()
    registered = {gw['id'] for gw in gateways}
    missing = {p: gid for gid, ids in by_gateway.items() if gid not in registered for p in ids}
    for gw in gateways:
        gw['profiles'] = by_gateway.get(gw['id'], [])
        if gw['id'] == DEFAULT_GATEWAY_ID:     # these ask for one that is not here, so the default answers them
            gw['fallback_profiles'] = missing
    return jsonify({
        'gateways': gateways,
        'active_gateway': _active_gateway_id(),
        'rpc_gateway': _rpc_gateway_id(),
        'default_gateway': DEFAULT_GATEWAY_ID,
    })


@admin_bp.route('/api/admin/gateways/<gateway_id>/configure', methods=['POST'])
def admin_gateway_configure(gateway_id):
    """Dispatch a configuration change to a framework's configure() (WO-2.2)."""
    from app.talk.gateway_manager import gateway_manager
    gw = gateway_manager.get(gateway_id)
    if gw is None:
        return jsonify({'error': f"Gateway '{gateway_id}' not registered"}), 404
    partial = request.get_json(silent=True) or {}
    try:
        result = gw.configure(partial)
    except Exception as exc:
        logger.error("gateway configure(%s) error: %s", gateway_id, exc)
        return jsonify({'ok': False, 'error': 'configure failed — see server logs'}), 502
    status = result.get('status')
    if status in ('applied', 'needs_restart'):
        return jsonify({'ok': True, 'status': status,
                        'message': result.get('detail', ''),
                        'changes': result.get('changes', [])})
    return jsonify({'ok': False, 'status': status or 'error',
                    'error': result.get('detail', 'configure failed')}), 400


# ---------------------------------------------------------------------------
# TTS fallback policy — chain + voice-gender map (WO-3.1)
# ---------------------------------------------------------------------------
# The fallback chain + voice-gender map live in config/tts-fallback.json and are
# read THROUGH app/talk/tts_fallback.py at runtime (app/talk/tts.py), so an edit
# here takes effect on the next utterance with no restart. These endpoints are
# admin-gated by app/factory.py (they live under /api/admin/).

_TTS_FALLBACK_CONFIG_PATH = _PROJECT_ROOT / 'config' / 'tts-fallback.json'


def _registered_tts_ids() -> set:
    """The set of registered TTS provider ids — the only valid chain members."""
    try:
        from app.talk.voices import list_providers
        ids = set()
        for p in list_providers(include_inactive=True, probe=False):
            pid = p.get('provider_id') or p.get('id')
            if pid:
                ids.add(pid)
        return ids
    except Exception as exc:
        logger.warning("could not enumerate TTS providers: %s", exc)
        return set()


@admin_bp.route('/api/admin/tts-fallback', methods=['GET'])
def get_tts_fallback():
    """Return the current TTS fallback policy + the valid provider id set.

    Response:
      {"chain": {...}, "voice_gender": {...}, "provider_ids": [...]}
    """
    from app.talk.tts_fallback import load_tts_fallback
    policy = load_tts_fallback()
    return jsonify({
        'chain': policy.get('chain', {}),
        'voice_gender': policy.get('voice_gender', {}),
        'provider_ids': sorted(_registered_tts_ids()),
    })


@admin_bp.route('/api/admin/tts-fallback', methods=['PUT'])
def update_tts_fallback():
    """Replace the TTS fallback policy (app/config/tts-fallback.json).

    Body: {"chain": {...}, "voice_gender": {...}}
    Validates every provider id against the live registry and rejects a chain
    with a cycle BEFORE writing. Writes in place, then invalidates the loader
    cache so the change is live on the next utterance.
    """
    from app.talk.tts_fallback import validate_fallback_policy, invalidate

    data = request.get_json(silent=True) or {}
    policy = {
        'chain': data.get('chain', {}),
        'voice_gender': data.get('voice_gender', {}),
    }

    valid_ids = _registered_tts_ids()
    if not valid_ids:
        return jsonify({'ok': False, 'error': 'TTS provider registry unavailable — '
                                              'cannot validate fallback chain'}), 503

    err = validate_fallback_policy(policy, valid_ids)
    if err:
        return jsonify({'ok': False, 'error': err}), 400

    # Preserve the _comment header if the existing file has one.
    out = {}
    try:
        existing = json.loads(_TTS_FALLBACK_CONFIG_PATH.read_text())
        if isinstance(existing, dict) and existing.get('_comment'):
            out['_comment'] = existing['_comment']
    except Exception:
        pass
    out['chain'] = policy['chain']
    out['voice_gender'] = policy['voice_gender']

    try:
        # Atomic write — this is a plain repo/config file (NOT a single-file
        # bind mount), so tmp+rename is safe and preferred here.
        tmp = _TTS_FALLBACK_CONFIG_PATH.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(out, indent=2))
        tmp.replace(_TTS_FALLBACK_CONFIG_PATH)
    except Exception as exc:
        logger.error("Failed to write tts-fallback.json: %s", exc)
        return jsonify({'ok': False, 'error': 'write failed — see server logs'}), 500

    invalidate()  # drop the mtime cache so the next utterance reads the new policy
    logger.info("TTS fallback policy updated (%d chain hops, %d voices)",
                len(policy['chain']), len(policy['voice_gender']))
    return jsonify({'ok': True, 'chain': policy['chain'],
                    'voice_gender': policy['voice_gender']})


# ---------------------------------------------------------------------------
# Ready-made pages that were not updated because the installed copy carries its
# own changes (app/pages/default_pages.py). Read only, platform admin only.
# ---------------------------------------------------------------------------

@admin_bp.route('/api/admin/default-pages/kept', methods=['GET'])
def get_kept_default_pages():
    """{"pages": {"<page>": {"installed": "<stamp>", "shipped": "<stamp>", "since": "<UTC>"}}}"""
    from app.keys.vault_routes import _is_operator
    from app.pages.default_pages import read_kept
    from app.files.paths import KEPT_PAGES_PATH
    if not _is_operator():
        return jsonify({'error': 'This list is for the platform operator.', 'code': 'platform_admin_only'}), 403
    return jsonify({'pages': read_kept(KEPT_PAGES_PATH)})


# ---------------------------------------------------------------------------
# Update manager panel (WO-4.2) — admin-gated wrappers over
# app/admin/update_manager.py. All live under /api/admin/ so they inherit the
# admin gate. The app-level /api/version* endpoints stay untouched (the main-app
# UpdateBanner still uses them); these are the operator-panel surface with an
# explicit preview → apply → verify → ROLLBACK flow.
# ---------------------------------------------------------------------------

def _update_manager():
    from app.admin.update_manager import UpdateManager
    return UpdateManager(_PROJECT_ROOT)


@admin_bp.route('/api/admin/update/status', methods=['GET'])
def admin_update_status():
    """Current version + deployment mode. Cheap — reads version.json/package.json
    and detects deployment type; no git fetch, no network."""
    try:
        mgr = _update_manager()
        version = {}
        vf = _PROJECT_ROOT / 'version.json'
        if vf.exists():
            try:
                version = json.loads(vf.read_text())
            except Exception:
                version = {}
        pkg_version = ''
        pf = _PROJECT_ROOT / 'package.json'
        if pf.exists():
            try:
                pkg_version = json.loads(pf.read_text()).get('version', '')
            except Exception:
                pass
        is_git = (_PROJECT_ROOT / '.git').is_dir()
        if is_git:   # version.json is written by an update, not by a rollback: the checkout itself is now
            version = {**version, 'commit': mgr._current_commit(), 'branch': mgr._current_branch()}
        return jsonify({
            'commit': version.get('commit', 'unknown'),
            'branch': version.get('branch', 'unknown'),
            'date': version.get('date', 'unknown'),
            'version': pkg_version,
            'deployment_type': mgr.detect_deployment_type(),
            'is_git_repo': is_git,
        })
    except Exception as exc:
        logger.error("admin update status failed: %s", exc)
        return jsonify({'error': 'Failed to read update status'}), 500


@admin_bp.route('/api/admin/update/preview', methods=['GET'])
def admin_update_preview():
    """Preview what an update WOULD change (git fetch + diff analysis, no
    mutation). Also reports which CLI agent / smart path would run + risk."""
    try:
        return jsonify(_update_manager().get_update_preview())
    except Exception as exc:
        logger.error("admin update preview failed: %s", exc)
        return jsonify({'error': 'Update preview failed — see server logs'}), 500


@admin_bp.route('/api/admin/update/verify', methods=['POST'])
def admin_update_verify():
    """Run the post-update health checks (import app.factory as app, parse routes, pip check).
    Read-only — safe to run any time to confirm the checkout is healthy."""
    try:
        return jsonify(_update_manager().verify())
    except Exception as exc:
        logger.error("admin update verify failed: %s", exc)
        return jsonify({'healthy': False, 'errors': ['verify failed — see server logs']}), 500


@admin_bp.route('/api/admin/update/apply', methods=['POST'])
def admin_update_apply():
    """Apply the intelligent update (analyse → agent/smart → verify → maybe
    rollback → schedule restart). Guarded by an explicit {"confirm": true} in the
    body so a stray GET/click can never trigger a live update."""
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return jsonify({'ok': False,
                        'error': 'confirmation required: POST {"confirm": true}'}), 400
    try:
        result = _update_manager().apply_update()
        ok = result.get('status') in ('success', 'current')
        return jsonify({'ok': ok, **result}), (200 if ok else 502)
    except Exception as exc:
        logger.error("admin update apply failed: %s", exc)
        return jsonify({'ok': False, 'error': 'Update apply failed — see server logs'}), 500


@admin_bp.route('/api/admin/update/rollback', methods=['POST'])
def admin_update_rollback():
    """Roll the checkout back to a prior commit (git reset --hard + restore any
    .pre-update backups). Requires an explicit {"target_commit": "<sha>"} — the
    panel captures the pre-update commit from /api/admin/update/status and passes
    it here."""
    data = request.get_json(silent=True) or {}
    target = (data.get('target_commit') or '').strip()
    if not target:
        return jsonify({'ok': False, 'error': 'target_commit is required'}), 400
    # Only allow short/long hex SHAs — never an arbitrary ref/command.
    if not all(c in '0123456789abcdefABCDEF' for c in target) or not (7 <= len(target) <= 40):
        return jsonify({'ok': False, 'error': 'target_commit must be a git SHA (7-40 hex chars)'}), 400
    try:
        mgr = _update_manager()
        if not mgr.rollback(target):
            return jsonify({'ok': False, 'error': f'Could not go back to {target}. Nothing was changed.'}), 500
        return jsonify({'ok': True, 'rolled_back_to': target,
                        'message': 'Rolled back. Restart the app to load the reverted code.'})
    except Exception as exc:
        logger.error("admin update rollback failed: %s", exc)
        return jsonify({'ok': False, 'error': 'Rollback failed — see server logs'}), 500


# ---------------------------------------------------------------------------
# Marketplace update-diff + one-click update (WO-5.1) — thin wrappers over
# app/plugins/plugins.py. Version-diff each installed plugin vs the catalog/GitHub
# registry; update reuses the install lifecycle (soft-archive + reinstall).
# ---------------------------------------------------------------------------

@admin_bp.route('/api/admin/plugins/updates', methods=['GET'])
def admin_plugins_updates():
    """Per-installed-plugin version diff vs the catalog/registry (update badges)."""
    try:
        from app.plugins.plugins import get_plugin_updates
        rows = get_plugin_updates()
        return jsonify({'plugins': rows,
                        'update_count': sum(1 for r in rows if r['update_available'])})
    except Exception as exc:
        logger.error("plugin updates check failed: %s", exc)
        return jsonify({'error': 'Failed to check plugin updates'}), 500


@admin_bp.route('/api/admin/plugins/<plugin_id>/update', methods=['POST'])
def admin_plugin_update(plugin_id):
    """One-click update: soft-archive the current plugin dir + reinstall the
    catalog/registry version. Rolls back the archive on failure."""
    from app.plugins.plugins import update_plugin, get_plugin
    if get_plugin(plugin_id) is None:
        return jsonify({'ok': False, 'error': f"Plugin '{plugin_id}' is not installed"}), 404
    data = request.get_json(silent=True) or {}
    config = data.get('config')
    try:
        result = update_plugin(plugin_id, config=config)
    except Exception as exc:
        logger.error("plugin update(%s) error: %s", plugin_id, exc)
        return jsonify({'ok': False, 'error': 'Update failed — see server logs'}), 500
    if result is None:
        return jsonify({'ok': False, 'error': 'Plugin not installed'}), 404
    if result.get('_error'):
        return jsonify({'ok': False, 'error': result['_error']}), 502
    return jsonify({'ok': True, 'plugin': result.get('name', plugin_id),
                    'version': result.get('version'),
                    'updated_from': result.get('_updated_from'),
                    'status': result.get('_status'),
                    'note': 'Restart the app (Plugins tab) to activate the updated plugin.'})


# ---------------------------------------------------------------------------
# Greetings editor helpers (WO-4.3) — the greetings blueprint already exposes
# GET /api/greetings + POST /api/greetings/add; these admin-gated wrappers add
# the two edit ops a compact editor needs (queue a one-shot next greeting, and
# remove a contextual entry). List-entry edits, not file deletes.
# ---------------------------------------------------------------------------

def _greetings_path():
    from app.talk.greetings import GREETINGS_PATH
    return GREETINGS_PATH


@admin_bp.route('/api/admin/greetings/queue', methods=['POST'])
def admin_greetings_queue():
    """Queue a one-shot 'next_greeting' used at the next session start."""
    from app.talk.greetings import _load, _save
    data = request.get_json(silent=True) or {}
    greeting = (data.get('greeting') or '').strip()
    if not greeting:
        return jsonify({'ok': False, 'error': 'greeting is required'}), 400
    if len(greeting) > 300:
        return jsonify({'ok': False, 'error': 'greeting too long (max 300)'}), 400
    d = _load()
    d['next_greeting'] = greeting
    _save(d)
    return jsonify({'ok': True, 'queued': greeting})


@admin_bp.route('/api/admin/greetings/remove-contextual', methods=['POST'])
def admin_greetings_remove_contextual():
    """Remove one contextual greeting by exact text (config-list edit)."""
    from app.talk.greetings import _load, _save
    data = request.get_json(silent=True) or {}
    text = (data.get('greeting') or '').strip()
    if not text:
        return jsonify({'ok': False, 'error': 'greeting is required'}), 400
    d = _load()
    contextual = d.get('greetings', {}).get('contextual', [])
    new_list = [g for g in contextual if g != text]
    if len(new_list) == len(contextual):
        return jsonify({'ok': False, 'error': 'greeting not found in contextual list'}), 404
    d['greetings']['contextual'] = new_list
    _save(d)
    return jsonify({'ok': True, 'remaining': len(new_list)})
