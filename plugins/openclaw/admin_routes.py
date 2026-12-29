"""OpenClaw admin HTTP routes and admin action, provided through hooks.

Moved out of the core admin blueprint. The routes keep the core's original
endpoint names (``admin.gateway_rpc_proxy``, ``admin.install_start``,
``admin.get_ai_config``, ``admin.update_ai_config``) so route baselines and
auth gates stay unchanged. The gateway RPC call is also exposed as the
``openclaw.gateway_rpc`` admin_actions provider; the core gates and runs it.
"""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Response, jsonify, request

logger = logging.getLogger(__name__)

_NOT_INSTALLED = "this add-on is not installed"


def _rpc_hook():
    try:
        from app.plugins.plugins import get_hook
        return get_hook('admin_gateway_rpc')
    except Exception:
        return None


def _allowed_rpc_methods():
    hook = _rpc_hook()
    return getattr(hook, 'ALLOWED_RPC_METHODS', frozenset()) if hook is not None else frozenset()


def _run_rpc(method: str, params: dict, timeout: float = 10.0) -> dict:
    from app.admin.admin import _run_rpc as _core_run_rpc
    return _core_run_rpc(method, params, timeout=timeout)


def _active_gateway_id() -> str | None:
    from app.admin.admin import _active_gateway_id as _core_active_gateway_id
    return _core_active_gateway_id()


def _gateway_rpc_call(data: dict):
    if _rpc_hook() is None:
        return {"ok": False, "error": _NOT_INSTALLED}, 404
    method = data.get('method', '').strip()
    params = data.get('params', {})

    if not method:
        return {"ok": False, "error": "Missing 'method' field"}, 400

    # Method allowlist guard (P7-T3 security audit)
    if method not in _allowed_rpc_methods():
        return {"ok": False, "error": f"Method '{method}' is not allowed"}, 403

    timeout = float(data.get('timeout', 10))
    result = _run_rpc(method, params, timeout=timeout)
    status_code = 200 if result['ok'] else 502
    return result, status_code


def gateway_rpc_proxy():
    """
    Proxy an arbitrary RPC call to the Gateway.

    Request body:
        {"method": "chat.abort", "params": {"sessionKey": "voice-main-6", "runId": "…"}}

    Response:
        {"ok": true, "result": <gateway response payload>}
        {"ok": false, "error": "<reason>"}

    Security note: this is an internal admin endpoint — do NOT expose it
    publicly without authentication middleware.
    """
    if _rpc_hook() is None:
        return jsonify({"ok": False, "error": _NOT_INSTALLED}), 404
    data = request.get_json(silent=True) or {}
    result, status_code = _gateway_rpc_call(data)
    return jsonify(result), status_code


def run_gateway_rpc_action(payload):
    """Admin action handler for one allowed gateway RPC call."""
    if _rpc_hook() is None:
        return {"ok": False, "error": _NOT_INSTALLED}, 404
    if not isinstance(payload, dict):
        payload = {}
    return _gateway_rpc_call(payload)


def install_start():
    """
    Trigger agent-driven framework installation.
    Sends install request to the active gateway and streams response as SSE.
    """
    hook = _rpc_hook()
    if hook is None:
        return jsonify({'ok': False, 'error': _NOT_INSTALLED}), 404
    import json as _json
    data = request.get_json(silent=True) or {}
    url = data.get('url', '').strip()
    if not url:
        return jsonify({'error': 'url is required'}), 400

    message = (
        f"[ADMIN INSTALL REQUEST] Please install this agent framework: {url}\n"
        "Steps to complete:\n"
        "1. Research the framework (README, install method, dependencies)\n"
        "2. Install it (pip install or equivalent)\n"
        "3. Write a connector file in providers/ or connectors/\n"
        "4. Run a quick test\n"
        "5. Register it\n"
        "Report each step as you complete it."
    )

    def generate():
        try:
            yield f"data: {_json.dumps({'type':'log','level':'section','message':f'Starting install: {url}'})}\n\n"
            yield f"data: {_json.dumps({'type':'log','step':'research','message':'Sending to agent...'})}\n\n"
            try:
                result = hook.send_install_chat(message)
                for line in result.split('\n'):
                    if line.strip():
                        yield f"data: {_json.dumps({'type':'log','message':line})}\n\n"
                yield f"data: {_json.dumps({'type':'done','message':'Agent completed'})}\n\n"
            except Exception as e:
                logger.error("Agent run gateway error: %s", e)
                yield f"data: {_json.dumps({'type':'log','level':'error','message':'Gateway error'})}\n\n"
        except Exception as e:
            logger.error("Agent run error: %s", e)
            yield f"data: {_json.dumps({'type':'log','level':'error','message':'Internal server error'})}\n\n"

    return Response(generate(), mimetype='text/event-stream', headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})


# ---------------------------------------------------------------------------
# AI Config — model selection + API keys (writes openclaw.json)
# ---------------------------------------------------------------------------

# Writable mount (template compose: single-file bind of the tenant's real
# openclaw.json). Older Phase-1.5 tenants only carry a read-only view at
# openclaw-client.json — reads fall back to it so the panel still shows the
# current model chain, but writes require the rw mount.
_OPENCLAW_CONFIG_PATH = Path('/app/runtime/openclaw.json')
_OPENCLAW_CONFIG_RO_FALLBACK = Path('/app/runtime/openclaw-client.json')

# Known providers and their config shape.
# Active chain is Z.AI account A ('zai') + account B ('zai_fb') — both route to
# api.z.ai/api/anthropic. MiniMax ('mx'), bigmodel-GLM, and Groq-for-LLM are
# DROPPED providers and must never be offered here (Groq stays TTS-only).
# _AI_PROVIDERS moved to config/ai-providers.json (WO-1.2). A module-level
# property-like accessor keeps every existing `_AI_PROVIDERS[...]` / `.items()`
# call site working while reading the loadable catalog (mtime-cached, with the
# historical inline dict as the guaranteed fallback). Assigning at import time is
# fine because the loader is cheap and cached; the catalog endpoint + this module
# always call load_ai_providers() fresh where a live edit must be reflected.
from app.talk.ai_providers import load_ai_providers as _load_ai_providers


class _AIProvidersProxy:
    """Read-only mapping proxy so `_AI_PROVIDERS` reflects app/config/ai-providers.json
    on every access without changing the many `_AI_PROVIDERS[pid]` call sites."""

    def _data(self):
        return _load_ai_providers()

    def __getitem__(self, key):
        return self._data()[key]

    def __contains__(self, key):
        return key in self._data()

    def get(self, key, default=None):
        return self._data().get(key, default)

    def items(self):
        return self._data().items()

    def keys(self):
        return self._data().keys()

    def values(self):
        return self._data().values()

    def __iter__(self):
        return iter(self._data())


_AI_PROVIDERS = _AIProvidersProxy()


def _parse_jsonc(text: str) -> dict:
    """Parse JSONC into a dict — string-aware (app.keys.vault implementation).

    The previous local regex approach (r'//[^\\n]*') destroyed every
    'https://…' baseUrl value, so parsing failed on effectively every real
    tenant config. app.keys.vault._parse_jsonc walks char-by-char and only
    strips comments outside string literals.
    """
    from app.keys.vault import _parse_jsonc as _vault_parse_jsonc
    return _vault_parse_jsonc(text)


def _oc_config_read_path() -> Path | None:
    """The config path to read: rw mount first, then the ro Phase-1.5 view."""
    if _OPENCLAW_CONFIG_PATH.exists():
        return _OPENCLAW_CONFIG_PATH
    if _OPENCLAW_CONFIG_RO_FALLBACK.exists():
        return _OPENCLAW_CONFIG_RO_FALLBACK
    return None


def _oc_config_writable() -> bool:
    return _OPENCLAW_CONFIG_PATH.exists() and os.access(_OPENCLAW_CONFIG_PATH, os.W_OK)


def _read_oc_config() -> dict:
    """Read the openclaw.json config file (rw mount or ro fallback)."""
    path = _oc_config_read_path()
    if not path:
        return {}
    try:
        return _parse_jsonc(path.read_text())
    except Exception as exc:
        logger.error(f"Failed to parse {path.name}: {exc}")
        return {}


def _write_oc_config(config: dict):
    """Write openclaw.json IN PLACE (single write, same inode).

    The file reaches this container as a single-file bind mount, so an
    atomic tmp+rename would (a) fail with EBUSY on the mount point and
    (b) even if it worked, swap the inode and never reach the host file
    the openclaw container watches. A backup copy is kept beside it in
    the container layer for immediate restore.
    """
    serialized = json.dumps(config, indent=2)
    try:
        backup = _OPENCLAW_CONFIG_PATH.parent / (
            _OPENCLAW_CONFIG_PATH.name + '.bak-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        )
        backup.write_text(_OPENCLAW_CONFIG_PATH.read_text())
    except Exception as exc:
        logger.warning(f"openclaw.json backup skipped: {exc}")
    with open(_OPENCLAW_CONFIG_PATH, 'w') as fh:
        fh.write(serialized)
        fh.flush()
        os.fsync(fh.fileno())


def _mask_key(key: str) -> str:
    """Mask an API key for display: show first 6 and last 4 chars."""
    if not key or len(key) < 12:
        return '***' if key else ''
    return key[:6] + '...' + key[-4:]


# OpenClaw redacts apiKey values in config.get responses with this marker —
# its presence means "a key is configured", nothing more.
_OC_REDACTED = '__OPENCLAW_REDACTED__'


def _get_effective_config() -> tuple[dict, str, str]:
    """Current openclaw config, gateway-first.

    Returns (config, source, base_hash) where source is 'gateway' | 'file' | ''.
    The gateway is authoritative (no mount/permission dependency — openclaw
    chmods its config 600 on startup, so file access is best-effort only).
    base_hash is the config.get hash needed by config.patch ('' when file-sourced).
    """
    result = _run_rpc('app.config.get', {}, timeout=8.0)
    if result.get('ok'):
        payload = result.get('result') or {}
        parsed = payload.get('parsed')
        if isinstance(parsed, dict) and parsed:
            return parsed, 'gateway', payload.get('hash', '')
    config = _read_oc_config()
    return config, ('file' if config else ''), ''


def get_ai_config():
    """
    Return the current AI model configuration + which API keys are set.
    """
    config, source, _hash = _get_effective_config()
    defaults = config.get('agents', {}).get('defaults', {})
    model_cfg = defaults.get('model', {})
    providers_cfg = config.get('models', {}).get('providers', {})

    primary = model_cfg.get('primary', '')
    fallbacks = model_cfg.get('fallbacks', [])
    fallback = fallbacks[0] if fallbacks else ''

    # Build provider status
    providers = {}
    for pid, pinfo in _AI_PROVIDERS.items():
        # Check if key is configured (in openclaw.json providers section)
        oc_prov = providers_cfg.get(pid, {})
        raw_key = oc_prov.get('apiKey', '')
        if raw_key == _OC_REDACTED:
            # Gateway redacts configured keys — try the env var for a mask.
            actual_key = os.environ.get(pinfo['envKey'], '') or raw_key
        elif raw_key.startswith('${') and raw_key.endswith('}'):
            # Env var reference like ${FOO} — check if the env var is set
            env_name = raw_key[2:-1]
            actual_key = os.environ.get(env_name, '')
        else:
            actual_key = raw_key
        # Provider not wired into openclaw.json yet, but its platform env key
        # exists — report it so the UI can offer one-click enable.
        if not actual_key:
            actual_key = os.environ.get(pinfo['envKey'], '')

        providers[pid] = {
            'name': pinfo['name'],
            'hasKey': bool(actual_key),
            'maskedKey': '•••' if actual_key == _OC_REDACTED else _mask_key(actual_key),
            'models': pinfo['models'],
            'configured': pid in providers_cfg,
        }

    return jsonify({
        'primary': primary,
        'fallback': fallback,
        'providers': providers,
        'subagentModel': defaults.get('subagents', {}).get('model', primary),
        'source': source,
    })


def _build_ai_config_partial(data: dict, config: dict) -> tuple[dict, list]:
    """Build a minimal deep-merge partial (config.patch shape) of ONLY the
    requested changes, against the current effective config. Returns
    (partial, change_log). Empty partial = nothing to change."""
    partial = {}
    changes = []

    providers_cfg = config.get('models', {}).get('providers', {})
    for pid, key_value in (data.get('keys') or {}).items():
        if pid not in _AI_PROVIDERS or not key_value:
            continue
        pinfo = _AI_PROVIDERS[pid]
        prov_partial = {'apiKey': key_value}
        if pid not in providers_cfg:
            # New provider — include the full shape so openclaw can use it.
            prov_partial.update({
                'baseUrl': pinfo['baseUrl'],
                'api': pinfo['api'],
                'models': [dict(m) for m in pinfo['models']],
            })
        partial.setdefault('models', {}).setdefault('providers', {})[pid] = prov_partial
        changes.append(f'apiKey:{pid}')

    defaults = config.get('agents', {}).get('defaults', {})
    model_cfg = defaults.get('model', {})
    agents_partial = {}

    new_primary = data.get('primary')
    if new_primary and new_primary != model_cfg.get('primary'):
        agents_partial.setdefault('model', {})['primary'] = new_primary
        agents_partial.setdefault('models', {})[new_primary] = {}
        # Subagent model follows primary
        agents_partial.setdefault('subagents', {})['model'] = new_primary
        changes.append(f'primary→{new_primary}')

    new_fallback = data.get('fallback')
    if new_fallback is not None:
        new_fallbacks = [new_fallback] if new_fallback else []
        if new_fallbacks != model_cfg.get('fallbacks', []):
            agents_partial.setdefault('model', {})['fallbacks'] = new_fallbacks
            if new_fallback:
                agents_partial.setdefault('models', {})[new_fallback] = {}
            changes.append(f'fallback→{new_fallback or "none"}')

    if agents_partial:
        partial['agents'] = {'defaults': agents_partial}
    return partial, changes


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def update_ai_config():
    """
    Update AI model configuration and/or API keys.

    Request body (all fields optional):
    {
        "primary": "zai/glm-5-turbo",
        "fallback": "zai_fb/glm-5-turbo",
        "keys": {
            "anthropic": "sk-ant-...",
            "openai": "sk-..."
        }
    }

    Write path: the gateway's config.patch RPC (schema-validated, hot-applied
    by openclaw itself, no file permissions involved). Falls back to a direct
    in-place file write only in local/self-hosted mode when the gateway is
    unreachable but the config file is writable.
    """
    data = request.get_json(silent=True) or {}

    # Validate model refs early — a typo here would land in openclaw.json.
    for field in ('primary', 'fallback'):
        val = data.get(field)
        if val and ('/' not in val or val.startswith('/') or val.endswith('/')):
            return jsonify({'error': f"{field} must be 'provider/model-id', got: {val}"}), 400

    # WO-2.2 — framework-generic dispatch. If the active profile's gateway is
    # NOT openclaw, route the model/key change through that framework's
    # configure() instead of the openclaw config.patch path (a Hermes-primary
    # tenant used to 502 here because only openclaw has a config RPC).
    active_gid = _active_gateway_id()
    if active_gid and active_gid != 'openclaw':
        from app.talk.gateway_manager import gateway_manager
        gw = gateway_manager.get(active_gid)
        if gw is not None:
            try:
                result = gw.configure(data)
            except Exception as exc:
                logger.error("framework configure(%s) failed: %s", active_gid, exc)
                return jsonify({'ok': False, 'error': f'{active_gid} configure failed: {exc}'}), 502
            status = result.get('status')
            if status in ('applied', 'needs_restart'):
                return jsonify({'ok': True, 'gateway': active_gid, 'status': status,
                                'message': result.get('detail', ''),
                                'changes': result.get('changes', [])})
            return jsonify({'ok': False, 'gateway': active_gid,
                            'error': result.get('detail', 'configure failed')}), 502

    config, source, base_hash = _get_effective_config()
    if not config:
        return jsonify({'error': 'Cannot read openclaw config — gateway unreachable and no '
                                 'readable openclaw.json mount'}), 500

    partial, changes = _build_ai_config_partial(data, config)
    if not partial:
        return jsonify({'ok': True, 'message': 'No changes'})

    # Path 1 — gateway config.patch (authoritative, schema-validated).
    if source == 'gateway':
        result = _run_rpc('app.config.patch', {'raw': json.dumps(partial), 'baseHash': base_hash},
                          timeout=15.0)
        if result.get('ok'):
            logger.info(f"AI Config: patched via gateway ({', '.join(changes)})")
            return jsonify({'ok': True, 'message': 'Config updated via OpenClaw gateway — '
                                                   'changes are validated and applied by openclaw itself.',
                            'changes': changes})
        logger.error(f"AI Config: gateway config.patch failed: {result.get('error')}")
        return jsonify({'ok': False, 'error': f"Gateway rejected config change: {result.get('error')}"}), 502

    # Path 2 — local mode: direct in-place file write.
    if not _oc_config_writable():
        return jsonify({'error': 'Gateway unreachable and openclaw.json is not writable from this '
                                 'container — cannot apply config changes.'}), 409
    try:
        _write_oc_config(_deep_merge(config, partial))
        logger.info(f"AI Config: wrote openclaw.json directly ({', '.join(changes)})")
        return jsonify({'ok': True, 'message': 'Config saved to openclaw.json. Restart the openclaw '
                                               'gateway if a change does not take effect.',
                        'changes': changes})
    except Exception as exc:
        logger.error(f"Failed to write openclaw.json: {exc}")
        return jsonify({'error': 'Write failed — see server logs'}), 500


def bind_admin_routes(app):
    """Register the moved admin routes on ``app`` under their original endpoints."""
    routes = (
        ('admin.gateway_rpc_proxy', gateway_rpc_proxy, '/api/admin/gateway/rpc', ['POST']),
        ('admin.install_start', install_start, '/api/admin/install/start', ['POST']),
        ('admin.get_ai_config', get_ai_config, '/api/admin/ai-config', ['GET']),
        ('admin.update_ai_config', update_ai_config, '/api/admin/ai-config', ['PUT']),
    )
    for endpoint, view, rule, methods in routes:
        if endpoint in app.view_functions:
            continue
        app.add_url_rule(rule, endpoint=endpoint, view_func=view, methods=methods)
