"""
app/plugins/plugins.py — Plugin auto-discovery and loading.

Scans PLUGIN_DIR for directories containing plugin.json manifests.
For each installed plugin:
  - Registers Flask blueprints (routes)
  - Copies canvas pages to runtime dir
  - Serves face scripts and CSS as static files
  - Builds an in-memory registry for the API

Plugins are installed by copying a plugin directory into PLUGIN_DIR.
Uninstalled by removing it. No Docker rebuild needed — just restart.

Plugin sources (checked in order):
  1. Local catalog at /app/plugin-catalog (volume mount, used by multi-tenant hosts)
  2. Remote catalog at GitHub (MCERQUA/openvoiceui-plugins registry.json)
     Downloaded on-demand when a user clicks "Install" in the admin panel.

Lifecycle hooks: plugins with "lifecycle" in their manifest can trigger
host-side operations (container provisioning) during install/uninstall.
"""

import json
import logging
import importlib
import importlib.util
import os
import re
import shutil
import tempfile
import threading
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

import requests

from app.admin import host_broker
from app.files.safe_open import Anchored  # no-follow I/O (agent-writable dirs)

logger = logging.getLogger(__name__)

# Where installed plugins live. PLUGIN_DIR overrides; the Docker image sets
# PLUGIN_DIR=/app/plugins (the documented volume mount). A bare install defaults to
# runtime/plugins (gitignored, writable), never the bundled plugins/ source tree.
from app.files.paths import PLUGIN_DIR, BUNDLED_PLUGIN_DIR, PLUGIN_CATALOG_DIR  # noqa: E402

# Remote plugin registry — community plugins on GitHub
REMOTE_REGISTRY_URL = os.getenv(
    "PLUGIN_REGISTRY_URL",
    "https://raw.githubusercontent.com/MCERQUA/openvoiceui-plugins/main/registry.json",
)
REMOTE_REPO_URL = os.getenv(
    "PLUGIN_REPO_URL",
    "https://github.com/MCERQUA/openvoiceui-plugins",
)
REMOTE_FETCH_TIMEOUT = 30

# Host provisioning service for plugins that need containers
PROVISION_TIMEOUT = 120

# Cache for remote registry (avoid re-fetching every request)
_remote_registry_cache: Optional[List[dict]] = None
_remote_registry_age: float = 0


def _broker_headers(username: str) -> dict:
    """SEC-059: the host broker binds every route (status/config/provision/deprovision)
    to the tenant in the path and requires X-Tenant-Token. Without the token the new
    broker answers 403/503 — never silently — and the old broker ignores the header."""
    return host_broker.auth_headers(username)


# Runtime registry: plugin_id → manifest dict + status
_registry: Dict[str, dict] = {}
_hooks: Dict[str, object] = {}
# Multi-provider hooks (app/plugins/hooks.py): many plugins may fill one hook.
# Single-provider hooks stay in _hooks for backward compatibility.
_hook_providers: Dict[str, List[object]] = {}
_hook_provider_keys: Dict[str, Dict[str, object]] = {}
# Each id() key keeps the provider object itself beside its owner/order value,
# so a stale entry cannot pass its owner or token to a new object at the same
# address (the object stays alive while the entry exists).
_hook_provider_owners: Dict[int, tuple] = {}
_hook_provider_orders: Dict[str, Dict[int, tuple]] = {}
_hook_provider_order_seq: int = 0
_hook_orders: Dict[str, int] = {}
_hook_order_seq: int = 0
_startup_hook_orders: Dict[str, int] = {}
_startup_hook_order_seq: int = 0
_current_plugin_id: Optional[str] = None
_startup_hooks: Dict[str, object] = {}
_startup_hook_owners: Dict[str, str] = {}
_startup_stops: Dict[str, object] = {}
_startup_registered_stops: Dict[str, object] = {}
_startup_returned_stops: Dict[str, object] = {}
_startup_workers: Dict[str, object] = {}
_hook_owners: Dict[str, str] = {}
_disabled_plugins: set = set()
_disabled_saved: Dict[str, dict] = {}
_failed_plugins: Dict[str, dict] = {}
_DISABLED_STORE_FILENAME = "disabled-plugins.json"
_disabled_store_error: Optional[str] = None
_disabled_store_aside: Optional[str] = None
_plugin_pages: Dict[str, set] = {}
_loaded_modules: Dict[str, object] = {}
_hooks_bootstrapped: bool = False
_plugins_loaded_roots: Optional[tuple] = None
_loaded_registry_id: Optional[int] = None
_ORDER_END = 10 ** 12
_url_map_lock = threading.RLock()


def _next_hook_order() -> int:
    global _hook_order_seq
    _hook_order_seq += 1
    return _hook_order_seq


def _next_provider_order() -> int:
    global _hook_provider_order_seq
    _hook_provider_order_seq += 1
    return _hook_provider_order_seq


def _next_startup_order() -> int:
    global _startup_hook_order_seq
    _startup_hook_order_seq += 1
    return _startup_hook_order_seq


def _provider_order_token(orders: dict, provider) -> Optional[int]:
    entry = orders.get(id(provider))
    if isinstance(entry, tuple) and len(entry) == 2 and entry[0] is provider:
        return entry[1]
    return None


def _set_provider_order(orders: dict, provider, token: int) -> None:
    orders[id(provider)] = (provider, token)


def _pop_provider_order(orders: dict, provider) -> Optional[int]:
    token = _provider_order_token(orders, provider)
    if token is not None:
        orders.pop(id(provider), None)
    return token


def _provider_owner_value(provider) -> Optional[str]:
    entry = _hook_provider_owners.get(id(provider))
    if isinstance(entry, tuple) and len(entry) == 2 and entry[0] is provider:
        return entry[1]
    return None


def _set_provider_owner(provider, owner: str) -> None:
    _hook_provider_owners[id(provider)] = (provider, owner)


def _pop_provider_owner(provider) -> Optional[str]:
    owner = _provider_owner_value(provider)
    if owner is not None:
        _hook_provider_owners.pop(id(provider), None)
    return owner


def _is_worker_handle(value) -> bool:
    return callable(getattr(value, "is_alive", None))


def _restore_legacy_order() -> None:
    ordered = sorted(_hooks.items(), key=lambda kv: _hook_orders.get(kv[0], _ORDER_END))
    _hooks.clear()
    _hooks.update(ordered)


def _restore_provider_order(name: str) -> None:
    bucket = _hook_providers.get(name)
    if not bucket:
        return
    orders = _hook_provider_orders.get(name) or {}

    def order_key(provider):
        token = _provider_order_token(orders, provider)
        return token if token is not None else _ORDER_END

    bucket.sort(key=order_key)


def _restore_startup_order() -> None:
    ordered = sorted(_startup_hooks.items(),
                     key=lambda kv: _startup_hook_orders.get(kv[0], _ORDER_END))
    _startup_hooks.clear()
    _startup_hooks.update(ordered)


def is_plugin_active(plugin_id: str) -> bool:
    """True if plugin_id is loaded (after load_plugins) or present on disk (before load_plugins)."""
    if plugin_id in _disabled_plugins or plugin_id in _failed_plugins:
        return False
    if plugin_id in _registry:
        return True
    if _plugins_loaded_roots == (BUNDLED_PLUGIN_DIR, PLUGIN_DIR) and _loaded_registry_id == id(_registry):
        return False
    return (
        (BUNDLED_PLUGIN_DIR / plugin_id / "plugin.json").is_file()
        or (PLUGIN_DIR / plugin_id / "plugin.json").is_file()
    )


def is_plugin_manifest_active(plugin_id: str, manifest: Optional[dict] = None) -> bool:
    """True when a plugin's declarations count as active right now.

    A switched-off or failed plugin is inactive. A runtime manifest that has
    not been through load_plugins yet still counts as active (the app may be
    read before load, or in a small setup without loaded roots).
    """
    if plugin_id in _disabled_plugins or plugin_id in _failed_plugins:
        return False
    if plugin_id in _registry:
        current = _registry.get(plugin_id)
        if isinstance(current, dict):
            status = current.get("_status")
            if status is not None and status != "active":
                return False
        return True
    if isinstance(manifest, dict):
        # A manifest supplied by the caller (read from disk) is judged by its
        # own state; being absent from a registry loaded from another tree is
        # not proof that it is switched off.
        status = manifest.get("_status")
        if status is not None and status != "active":
            return False
        return True
    if _plugins_loaded_roots == (BUNDLED_PLUGIN_DIR, PLUGIN_DIR) and _loaded_registry_id == id(_registry):
        return False
    return True


def get_loaded_plugin_ids() -> frozenset:
    return frozenset(pid for pid in _registry.keys() if pid not in _disabled_plugins)


def plugin_page_disabled(filename: str) -> bool:
    """True when filename is a page of a plugin that is switched off or failed right now."""
    hidden = set(_disabled_plugins) | set(_failed_plugins)
    if not hidden:
        return False
    for pid in hidden:
        if filename in _plugin_pages.get(pid, ()):
            return True
    return False


def record_plugin_endpoints(app, owner: str, rules) -> None:
    """Remember the Flask rules a plugin added, so the plugin can be switched off and on."""
    if not owner:
        return
    owned = app.extensions.setdefault("_plugin_endpoint_rules", {})
    by_ep = owned.setdefault(owner, {})
    for rule in rules:
        bucket = by_ep.setdefault(rule.endpoint, [])
        if not any(existing is rule for existing in bucket):
            bucket.append(rule)


def _install_disable_guard(app) -> None:
    """Answer 404 for a rule of a switched-off plugin that is still in the URL matcher."""
    if app.extensions.get("_plugin_disable_guard"):
        return
    app.extensions["_plugin_disable_guard"] = True
    from flask import jsonify, request

    def _disabled_plugin_route_guard():
        rule = getattr(request, "url_rule", None)
        endpoints = app.extensions.get("_disabled_plugin_endpoints") or ()
        if rule is not None and rule.endpoint in endpoints:
            return jsonify({"error": "plugin is switched off"}), 404
        return None

    app.before_request_funcs.setdefault(None, []).insert(0, _disabled_plugin_route_guard)


def register_hook(name: str, provider) -> None:
    """Register an optional plugin capability hook consumed by core without direct imports."""
    _hooks[name] = provider
    if name not in _hook_orders:
        _hook_orders[name] = _next_hook_order()
    if _current_plugin_id:
        _hook_owners[name] = _current_plugin_id


def register_hook_provider(name: str, provider, key: Optional[str] = None,
                           plugin: Optional[str] = None) -> None:
    """Add one provider to a multi-provider plugin hook.

    The provider is checked against the hook's one fixed plain-dict shape before
    it is stored; a bad shape raises and changes nothing. The error names the
    plugin (``plugin`` argument or the plugin being loaded) and the bad key.
    A repeated registration with the same ``key`` replaces that provider in
    place, which keeps plugin bind functions idempotent when create_app() runs
    more than once. Providers without a key are deduplicated by identity.
    """
    if not name:
        return
    from app.plugins import hooks as _hook_defs
    owner = plugin if plugin is not None else _current_plugin_id
    _hook_defs.validate_provider(name, provider, plugin=owner, key=key)
    if provider is None:
        return
    bucket = _hook_providers.setdefault(name, [])
    orders = _hook_provider_orders.setdefault(name, {})
    if key is not None:
        keys = _hook_provider_keys.setdefault(name, {})
        previous = keys.get(key)
        if previous is not None:
            token = (_provider_order_token(orders, previous)
                     if previous is provider else _pop_provider_order(orders, previous))
            if previous is not provider:
                _pop_provider_owner(previous)
            for i, existing in enumerate(bucket):
                if existing is previous:
                    bucket[i] = provider
                    break
            else:
                bucket.append(provider)
            _set_provider_owner(provider, owner or "<unknown>")
            _set_provider_order(orders, provider,
                                token if token is not None else _next_provider_order())
            keys[key] = provider
            return
        keys[key] = provider
        bucket.append(provider)
        _set_provider_owner(provider, owner or "<unknown>")
        _set_provider_order(orders, provider, _next_provider_order())
        return
    if not any(existing is provider for existing in bucket):
        bucket.append(provider)
    if _provider_order_token(orders, provider) is None:
        _set_provider_order(orders, provider, _next_provider_order())
    _set_provider_owner(provider, owner or "<unknown>")


def hook_provider_owner(name: str, provider) -> Optional[str]:
    """Plugin id that registered this provider, if known."""
    for known in _hook_providers.get(name, ()):
        if known is provider:
            owner = _provider_owner_value(provider)
            return None if owner in (None, "<unknown>") else owner
    return None


def get_hook_providers(name: str) -> list:
    """Return the providers registered for a multi-provider hook.

    Bundled plugin manifests are bootstrapped once on first use, just as for
    get_hook(). The returned list is a copy: callers may inspect it freely.
    """
    if not _hooks_bootstrapped:
        _bootstrap_bundled_hooks()
    return list(_hook_providers.get(name, ()))


def register_startup_hook(name: str, fn, stop=None) -> None:
    """Register a plugin background startup hook called from server entry point."""
    _startup_hooks[name] = fn
    if name not in _startup_hook_orders:
        _startup_hook_orders[name] = _next_startup_order()
    if _current_plugin_id:
        _startup_hook_owners[name] = _current_plugin_id
    if stop is not None:
        _startup_registered_stops[name] = stop
        _startup_stops[name] = stop


def _record_startup_result(name: str, result) -> None:
    """Keep a returned worker thread and/or returned stop callable for switch-off."""
    if _is_worker_handle(result):
        _startup_workers[name] = result
    elif callable(result):
        _startup_returned_stops[name] = result
    registered = _startup_registered_stops.get(name)
    returned = _startup_returned_stops.get(name)
    if registered is not None:
        _startup_stops[name] = registered
    elif returned is not None:
        _startup_stops[name] = returned


def run_startup_hooks() -> None:
    """Invoke all registered plugin startup hooks (non-fatal per hook)."""
    for name, fn in list(_startup_hooks.items()):
        try:
            result = fn()
            _record_startup_result(name, result)
        except Exception:
            logger.exception("Plugin startup hook %s failed", name)


def _snapshot_runtime_registrations() -> dict:
    return {
        "hooks": dict(_hooks),
        "hook_owners": dict(_hook_owners),
        "hook_orders": dict(_hook_orders),
        "hook_order_seq": _hook_order_seq,
        "providers": {k: list(v) for k, v in _hook_providers.items()},
        "provider_keys": {k: dict(v) for k, v in _hook_provider_keys.items()},
        "provider_owners": dict(_hook_provider_owners),
        "provider_orders": {k: dict(v) for k, v in _hook_provider_orders.items()},
        "provider_order_seq": _hook_provider_order_seq,
        "startup_hooks": dict(_startup_hooks),
        "startup_hook_owners": dict(_startup_hook_owners),
        "startup_stops": dict(_startup_stops),
        "startup_registered_stops": dict(_startup_registered_stops),
        "startup_returned_stops": dict(_startup_returned_stops),
        "startup_workers": dict(_startup_workers),
        "startup_hook_orders": dict(_startup_hook_orders),
        "startup_hook_order_seq": _startup_hook_order_seq,
    }


def _restore_runtime_registrations(snap: dict) -> None:
    global _hook_order_seq, _hook_provider_order_seq, _startup_hook_order_seq
    _hooks.clear()
    _hooks.update(snap["hooks"])
    _hook_owners.clear()
    _hook_owners.update(snap["hook_owners"])
    _hook_orders.clear()
    _hook_orders.update(snap["hook_orders"])
    _hook_order_seq = snap["hook_order_seq"]
    _hook_providers.clear()
    _hook_providers.update({k: list(v) for k, v in snap["providers"].items()})
    _hook_provider_keys.clear()
    _hook_provider_keys.update({k: dict(v) for k, v in snap["provider_keys"].items()})
    _hook_provider_owners.clear()
    _hook_provider_owners.update(snap["provider_owners"])
    _hook_provider_orders.clear()
    _hook_provider_orders.update({k: dict(v) for k, v in snap["provider_orders"].items()})
    _hook_provider_order_seq = snap["provider_order_seq"]
    _startup_hooks.clear()
    _startup_hooks.update(snap["startup_hooks"])
    _startup_hook_owners.clear()
    _startup_hook_owners.update(snap["startup_hook_owners"])
    _startup_stops.clear()
    _startup_stops.update(snap["startup_stops"])
    _startup_registered_stops.clear()
    _startup_registered_stops.update(snap["startup_registered_stops"])
    _startup_returned_stops.clear()
    _startup_returned_stops.update(snap["startup_returned_stops"])
    _startup_workers.clear()
    _startup_workers.update(snap["startup_workers"])
    _startup_hook_orders.clear()
    _startup_hook_orders.update(snap["startup_hook_orders"])
    _startup_hook_order_seq = snap["startup_hook_order_seq"]


_FLASK_STATE_ATTRS = (
    "view_functions",
    "before_request_funcs",
    "after_request_funcs",
    "teardown_request_funcs",
    "url_value_preprocessors",
    "url_default_functions",
    "template_context_processors",
    "error_handler_spec",
    "teardown_appcontext_funcs",
    "shell_context_processors",
    "url_build_error_handlers",
    "blueprints",
)


def _clone_flask_state(value):
    """Copy Flask state containers while keeping callables blueprints as objects."""
    if isinstance(value, dict):
        if hasattr(value, "default_factory"):
            try:
                cloned = type(value)(value.default_factory)
            except TypeError:
                cloned = {}
        else:
            cloned = {}
        for key, item in value.items():
            cloned[key] = _clone_flask_state(item)
        return cloned
    if isinstance(value, list):
        return [_clone_flask_state(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_clone_flask_state(item) for item in value)
    if isinstance(value, set):
        return {_clone_flask_state(item) for item in value}
    return value


def _snapshot_flask_state(app) -> dict:
    return {
        name: _clone_flask_state(getattr(app, name))
        for name in _FLASK_STATE_ATTRS
        if hasattr(app, name)
    }


def _restore_flask_state(app, snapshot: dict) -> None:
    for name, saved in snapshot.items():
        current = getattr(app, name, None)
        restored = _clone_flask_state(saved)
        if isinstance(current, dict) and isinstance(restored, dict):
            current.clear()
            current.update(restored)
        elif isinstance(current, list) and isinstance(restored, list):
            current[:] = restored
        else:
            setattr(app, name, restored)


def _snapshot_url_rules(app) -> dict:
    """Keep the exact rule objects in every endpoint bucket before a plugin runs."""
    return {
        endpoint: list(bucket)
        for endpoint, bucket in app.url_map._rules_by_endpoint.items()
    }


def _mark_url_map_changed(app) -> None:
    """Rebuild Werkzeug's matcher after direct _rules_by_endpoint edits.

    Werkzeug's StateMachineMatcher has no remove(); it only ever adds rules.
    Clearing a bucket from _rules_by_endpoint therefore hides a rule from
    iter_rules() but leaves it matchable until the matcher is rebuilt. That
    is why a switched-off WebSocket rule still answered 400 (WebsocketMismatch)
    before Flask's request guard could say 404.
    """
    try:
        with _url_map_lock:
            url_map = app.url_map
            rules = [rule for bucket in url_map._rules_by_endpoint.values()
                     for rule in bucket]
            matcher = type(url_map._matcher)(url_map.merge_slashes)
            for rule in rules:
                matcher.add(rule)
            # Sort the new matcher while it is still private; only a fully
            # sorted matcher may be published to readers.
            matcher_update = getattr(matcher, "update", None)
            if callable(matcher_update):
                matcher_update()
            remap_lock = getattr(url_map, "_remap_lock", None)
            if remap_lock is not None:
                remap_lock.acquire()
            try:
                url_map._matcher = matcher
                for bucket in url_map._rules_by_endpoint.values():
                    try:
                        bucket.sort(key=lambda rule: rule.build_compare_key())
                    except (AttributeError, TypeError):
                        pass
                url_map._remap = False
            finally:
                if remap_lock is not None:
                    remap_lock.release()
            # Map.update() is kept as the public change notification, but the
            # matcher is already sorted and _remap is false, so it is a no-op.
            url_map.update()
    except Exception:
        logger.exception("Could not rebuild URL matcher after plugin route change")


def _rollback_plugin_routes(app, plugin_id: str, route_snapshot) -> None:
    if route_snapshot is None:
        return
    with _url_map_lock:
        if isinstance(route_snapshot, dict):
            old_buckets = route_snapshot
            old_rule_ids = {
                id(rule)
                for bucket in old_buckets.values()
                for rule in bucket
            }
            current_buckets = app.url_map._rules_by_endpoint
            added_rules = [
                rule
                for bucket in current_buckets.values()
                for rule in bucket
                if id(rule) not in old_rule_ids
            ]
            disabled_eps = app.extensions.setdefault("_disabled_plugin_endpoints", set())
            changed = bool(added_rules)
            for rule in added_rules:
                if rule.endpoint not in old_buckets:
                    disabled_eps.add(rule.endpoint)
            # Endpoints that did not exist before are removed; endpoints that
            # existed before get their exact old rule objects back.
            for endpoint, bucket in list(current_buckets.items()):
                if endpoint in old_buckets:
                    continue
                if bucket:
                    current_buckets[endpoint] = []
                    changed = True
            for endpoint, old_rules in old_buckets.items():
                current = current_buckets.get(endpoint)
                if current is None:
                    current_buckets[endpoint] = list(old_rules)
                    changed = True
                    continue
                if (len(current) != len(old_rules)
                        or any(a is not b for a, b in zip(current, old_rules))):
                    current[:] = list(old_rules)
                    changed = True
            if added_rules:
                record_plugin_endpoints(app, plugin_id, added_rules)
            app.extensions.get("_plugin_endpoint_rules", {}).pop(plugin_id, None)
            if changed:
                _mark_url_map_changed(app)
            return

        # Backwards-compatible path: route_snapshot is a set of rule ids.
        route_rule_ids_before = route_snapshot
        added_rules = [rule for rule in app.url_map.iter_rules()
                       if id(rule) not in route_rule_ids_before]
        if added_rules:
            record_plugin_endpoints(app, plugin_id, added_rules)
        owned = (app.extensions.get("_plugin_endpoint_rules") or {}).pop(plugin_id, {}) or {}
        disabled_eps = app.extensions.setdefault("_disabled_plugin_endpoints", set())
        changed = False
        for endpoint in owned:
            if endpoint in app.url_map._rules_by_endpoint:
                bucket = app.url_map._rules_by_endpoint[endpoint]
                kept = [rule for rule in bucket if id(rule) in route_rule_ids_before]
                if kept:
                    if len(kept) != len(bucket):
                        bucket[:] = kept
                        changed = True
                else:
                    bucket[:] = []
                    disabled_eps.add(endpoint)
                    changed = True
        if changed:
            _mark_url_map_changed(app)


def _switch_off_plugin_runtime(app, plugin_id: str) -> dict:
    saved = {"legacy": {}, "providers": [], "startup": {}, "routes": {}}
    for name, owner in list(_hook_owners.items()):
        if owner == plugin_id and name in _hooks:
            token = _hook_orders.pop(name, None)
            saved["legacy"][name] = (_hooks.pop(name), token)
            _hook_owners.pop(name, None)
    for hname, bucket in list(_hook_providers.items()):
        keys = _hook_provider_keys.get(hname, {})
        orders = _hook_provider_orders.get(hname, {})
        kept = []
        for provider in bucket:
            owner = _provider_owner_value(provider)
            if owner == plugin_id:
                key = next((k for k, v in list(keys.items()) if v is provider), None)
                token = _pop_provider_order(orders, provider)
                saved["providers"].append((hname, provider, key, owner, token))
                if key is not None and keys.get(key) is provider:
                    keys.pop(key, None)
                _pop_provider_owner(provider)
            else:
                kept.append(provider)
        _hook_providers[hname] = kept
    for name, owner in list(_startup_hook_owners.items()):
        if owner == plugin_id and name in _startup_hooks:
            stop = _startup_stops.get(name)
            if callable(stop):
                try:
                    stop()
                except Exception:
                    logger.exception("Plugin startup hook %s stop failed", name)
            worker = _startup_workers.get(name)
            if _is_worker_handle(worker) and worker.is_alive():
                logger.warning(
                    "Plugin startup hook %s: worker did not end after stop; still alive while switched off",
                    name,
                )
            saved["startup"][name] = {
                "fn": _startup_hooks.pop(name),
                "owner": owner,
                "stop": stop,
                "registered_stop": _startup_registered_stops.get(name),
                "returned_stop": _startup_returned_stops.get(name),
                "worker": worker,
                "order": _startup_hook_orders.get(name),
            }
            _startup_hook_owners.pop(name, None)
            _startup_stops.pop(name, None)
            _startup_registered_stops.pop(name, None)
            _startup_returned_stops.pop(name, None)
            _startup_workers.pop(name, None)
            _startup_hook_orders.pop(name, None)
    owned_routes = (app.extensions.get("_plugin_endpoint_rules") or {}).get(plugin_id) or {}
    disabled_eps = app.extensions.setdefault("_disabled_plugin_endpoints", set())
    changed_routes = False
    for endpoint, rules in owned_routes.items():
        if endpoint in app.url_map._rules_by_endpoint:
            saved["routes"][endpoint] = list(app.url_map._rules_by_endpoint[endpoint])
            app.url_map._rules_by_endpoint[endpoint] = []
            disabled_eps.add(endpoint)
            changed_routes = True
    if changed_routes:
        _mark_url_map_changed(app)
    return saved


class DisabledPluginsWriteError(RuntimeError):
    """The switched-off plugin list could not be saved; running state was not changed."""


def disabled_plugins_file() -> Path:
    """Path of the one small JSON file that keeps the switched-off plugin list.

    It lives in the same durable data folder as the other settings files
    (the folder that holds usage.db / OVUI_DB_PATH).
    """
    from app.files import paths
    return Path(paths.DB_PATH).parent / _DISABLED_STORE_FILENAME


def get_disabled_plugins_error() -> Optional[str]:
    """Why the switched-off plugin list could not be read, or None if it was fine."""
    return _disabled_store_error


def _read_disabled_plugins() -> set:
    """Read the switched-off plugin list before plugins load.

    A missing file means no plugin is switched off. Any read or format problem
    is logged and kept in _disabled_store_error so the API can say so; it is
    never silently treated as "all on".
    """
    global _disabled_store_error, _disabled_store_aside
    path = disabled_plugins_file()
    _disabled_store_error = None
    _disabled_store_aside = None
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return set()
    except Exception as exc:
        _disabled_store_error = f"cannot read {path}: {type(exc).__name__}: {exc}"
        logger.warning(
            "Plugin system: %s; no plugin is treated as switched off",
            _disabled_store_error,
        )
        return set()
    try:
        data = json.loads(raw)
    except Exception as exc:
        _disabled_store_error = f"cannot read {path}: invalid JSON ({exc})"
        logger.warning(
            "Plugin system: %s; no plugin is treated as switched off",
            _disabled_store_error,
        )
        return set()
    if not isinstance(data, list):
        _disabled_store_error = (
            f"cannot read {path}: expected a JSON list of plugin ids"
        )
        logger.warning(
            "Plugin system: %s; no plugin is treated as switched off",
            _disabled_store_error,
        )
        return set()
    valid = {item for item in data if isinstance(item, str) and item}
    bad = [item for item in data if not (isinstance(item, str) and item)]
    if bad:
        _disabled_store_error = (
            f"cannot read {path}: expected a JSON list of plugin ids; "
            f"kept {len(valid)} valid id(s), ignored {len(bad)} bad entry/entries"
        )
        logger.warning("Plugin system: %s", _disabled_store_error)
    return valid


def _move_unreadable_store_aside(path: Path) -> Path:
    """Rename a damaged or unreadable list beside itself so a later write never overwrites it."""
    aside = path.with_name(f"{path.name}.damaged")
    n = 1
    while aside.exists():
        aside = path.with_name(f"{path.name}.damaged.{n}")
        n += 1
    path.rename(aside)
    logger.warning(
        "Plugin system: moved unreadable %s aside to %s before writing a new list",
        path.name, aside.name,
    )
    return aside


def _write_disabled_plugins(plugin_ids) -> None:
    """Write the switched-off plugin list in one step: temp file beside it, then rename."""
    global _disabled_store_error, _disabled_store_aside
    path = disabled_plugins_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(sorted(plugin_ids), fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_name, 0o644)
        if _disabled_store_error and path.exists() and not _disabled_store_aside:
            prior = _disabled_store_error
            aside = _move_unreadable_store_aside(path)
            _disabled_store_aside = aside.name
            _disabled_store_error = (
                f"{prior}; damaged list moved aside to {aside.name} (kept, not deleted)"
            )
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    if not _disabled_store_aside:
        _disabled_store_error = None


def disable_plugin(app, plugin_id: str) -> Optional[dict]:
    """Switch a loaded plugin off in the running app: routes, hooks, pages, background work."""
    with _url_map_lock:
        return _disable_plugin_locked(app, plugin_id)


def _disable_plugin_locked(app, plugin_id: str) -> Optional[dict]:
    manifest = _registry.get(plugin_id)
    if manifest is None:
        return None
    if plugin_id in _disabled_plugins:
        return manifest
    new_ids = set(_disabled_plugins) | {plugin_id}
    try:
        _write_disabled_plugins(new_ids)
    except Exception as exc:
        raise DisabledPluginsWriteError(
            f"could not save switched-off plugins: {type(exc).__name__}: {exc}"
        ) from exc
    try:
        from app.talk.gateway_manager import gateway_manager
        gateway_manager.deactivate_plugin(plugin_id)
    except Exception:
        logger.exception("[Plugin:%s] Gateway deactivate failed", plugin_id)
    _disabled_saved[plugin_id] = _switch_off_plugin_runtime(app, plugin_id)
    _disabled_plugins.add(plugin_id)
    manifest["_status"] = "disabled"
    logger.info("[Plugin:%s] Switched off", plugin_id)
    return manifest


def enable_plugin(app, plugin_id: str) -> Optional[dict]:
    """Switch a previously disabled plugin back on with the same routes, hooks, pages and background work."""
    with _url_map_lock:
        return _enable_plugin_locked(app, plugin_id)


def _enable_plugin_locked(app, plugin_id: str) -> Optional[dict]:
    manifest = _registry.get(plugin_id)
    if manifest is None:
        return None
    if plugin_id not in _disabled_plugins:
        return manifest
    new_ids = set(_disabled_plugins) - {plugin_id}
    try:
        _write_disabled_plugins(new_ids)
    except Exception as exc:
        raise DisabledPluginsWriteError(
            f"could not save switched-off plugins: {type(exc).__name__}: {exc}"
        ) from exc
    saved = _disabled_saved.pop(plugin_id, {})
    _disabled_plugins.discard(plugin_id)
    manifest["_status"] = "active"
    try:
        from app.talk.gateway_manager import gateway_manager
        gateway_manager.activate_plugin(plugin_id)
    except Exception:
        logger.exception("[Plugin:%s] Gateway activate failed", plugin_id)
    for name, record in (saved.get("legacy") or {}).items():
        if isinstance(record, tuple) and len(record) == 2:
            provider, token = record
        else:
            provider, token = record, None
        _hooks[name] = provider
        _hook_owners[name] = plugin_id
        if token is not None:
            _hook_orders[name] = token
        elif name not in _hook_orders:
            _hook_orders[name] = _next_hook_order()
    if saved.get("legacy"):
        _restore_legacy_order()
    for record in saved.get("providers") or []:
        if len(record) == 5:
            hname, provider, key, owner, token = record
        else:
            hname, provider, key, owner = record
            token = None
        bucket = _hook_providers.setdefault(hname, [])
        keys = _hook_provider_keys.setdefault(hname, {})
        orders = _hook_provider_orders.setdefault(hname, {})
        if key is not None:
            keys[key] = provider
        if not any(existing is provider for existing in bucket):
            bucket.append(provider)
        _set_provider_order(orders, provider,
                            token if token is not None else _next_provider_order())
        _set_provider_owner(provider, owner or plugin_id)
        _restore_provider_order(hname)
    disabled_eps = app.extensions.setdefault("_disabled_plugin_endpoints", set())
    changed_routes = False
    for endpoint, rules in (saved.get("routes") or {}).items():
        app.url_map._rules_by_endpoint[endpoint] = rules
        disabled_eps.discard(endpoint)
        changed_routes = True
    if changed_routes:
        _mark_url_map_changed(app)
    for name, record in (saved.get("startup") or {}).items():
        if not isinstance(record, dict):
            fn, owner = record
            record = {"fn": fn, "owner": owner}
        fn = record.get("fn")
        owner = record.get("owner")
        _startup_hooks[name] = fn
        if owner:
            _startup_hook_owners[name] = owner
        token = record.get("order")
        if token is not None:
            _startup_hook_orders[name] = token
        elif name not in _startup_hook_orders:
            _startup_hook_orders[name] = _next_startup_order()
        registered = record.get("registered_stop")
        if registered is not None:
            _startup_registered_stops[name] = registered
        worker = record.get("worker")
        if _is_worker_handle(worker) and worker.is_alive():
            logger.warning(
                "Plugin startup hook %s did not end before switch-on; still alive, not starting a second worker",
                name,
            )
            _startup_workers[name] = worker
            if record.get("stop") is not None:
                _startup_stops[name] = record.get("stop")
            if record.get("returned_stop") is not None:
                _startup_returned_stops[name] = record.get("returned_stop")
            continue
        _startup_workers.pop(name, None)
        _startup_returned_stops.pop(name, None)
        if registered is not None:
            _startup_stops[name] = registered
        else:
            _startup_stops.pop(name, None)
        try:
            result = fn()
            _record_startup_result(name, result)
        except Exception:
            logger.exception("Plugin startup hook %s failed on re-enable", name)
    if saved.get("startup"):
        _restore_startup_order()
    logger.info("[Plugin:%s] Switched on", plugin_id)
    return manifest


def _scan_plugin_dirs(include_bundled: bool) -> List[Path]:
    scan_dirs: List[Path] = []
    seen_roots: set[str] = set()
    if include_bundled and BUNDLED_PLUGIN_DIR.is_dir():
        key = str(BUNDLED_PLUGIN_DIR.resolve())
        seen_roots.add(key)
        scan_dirs.append(BUNDLED_PLUGIN_DIR)
    if PLUGIN_DIR.is_dir():
        key = str(PLUGIN_DIR.resolve())
        if key not in seen_roots:
            seen_roots.add(key)
            scan_dirs.append(PLUGIN_DIR)
    return scan_dirs


def _load_plugin_module(plugin_id: str, plugin_dir: Path, module_ref: str, suffix: str):
    if module_ref.endswith(".py"):
        module_path = plugin_dir / module_ref
        if not module_path.is_file():
            return None
        cache_key = str(module_path.resolve())
        cached = _loaded_modules.get(cache_key)
        if cached is not None:
            return cached
        spec = importlib.util.spec_from_file_location(
            f"plugin_{plugin_id}_{suffix}", str(module_path)
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _loaded_modules[cache_key] = mod
        return mod
    return importlib.import_module(module_ref)


def _available_plugin_ids(plugin_dirs) -> set:
    """Ids of every plugin folder present during this scan (used for requires_plugins)."""
    available = set()
    for plugin_dir in plugin_dirs:
        manifest_path = plugin_dir / "plugin.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text())
        except Exception:
            continue
        available.add(str(manifest.get("id", plugin_dir.name)))
    return available


def _missing_requirements(manifest: dict, available: set) -> list:
    """Required plugin ids that are not present in this scan."""
    required = manifest.get("requires_plugins")
    if not isinstance(required, list):
        return []
    missing = []
    for req in required:
        if isinstance(req, str) and req and req not in available and req not in missing:
            missing.append(req)
    return missing


def _bootstrap_bundled_hooks() -> None:
    """Lazily register stateless hooks from bundled plugins (no Flask app binding)."""
    global _hooks_bootstrapped, _current_plugin_id
    if _hooks_bootstrapped:
        return
    _hooks_bootstrapped = True
    roots = list(_scan_plugin_dirs(include_bundled=True))
    all_dirs = [plugin_dir for root in roots if root.is_dir()
                for plugin_dir in sorted(root.iterdir()) if plugin_dir.is_dir()]
    available = _available_plugin_ids(all_dirs)
    for root in roots:
        for plugin_dir in sorted(root.iterdir()):
            if not plugin_dir.is_dir():
                continue
            manifest_path = plugin_dir / "plugin.json"
            if not manifest_path.is_file():
                continue
            plugin_id = plugin_dir.name
            previous_plugin = _current_plugin_id
            try:
                manifest = json.loads(manifest_path.read_text())
                plugin_id = manifest.get("id", plugin_dir.name)
                missing = _missing_requirements(manifest, available)
                if missing:
                    logger.info("Plugin %s is switched off: it needs %s", plugin_id, ", ".join(missing))
                    continue
                hook_cfg = manifest.get("app_hooks")
                if not isinstance(hook_cfg, dict):
                    continue
                mod_ref = hook_cfg.get("module")
                setup_fn_name = hook_cfg.get("setup")
                if not mod_ref or not setup_fn_name:
                    continue
                plugin_id = manifest.get("id", plugin_dir.name)
                _current_plugin_id = plugin_id
                mod = _load_plugin_module(plugin_id, plugin_dir, mod_ref, "hooks")
                fn = getattr(mod, setup_fn_name, None) if mod else None
                if callable(fn):
                    fn()
            except Exception as exc:
                logger.warning("Failed to bootstrap hooks for plugin %s: %s", plugin_dir.name, exc)
            finally:
                _current_plugin_id = previous_plugin


def get_hook(name: str, default=None):
    """Return a registered plugin hook provider, lazily bootstrapping bundled hooks once."""
    if name not in _hooks and not _hooks_bootstrapped:
        _bootstrap_bundled_hooks()
    return _hooks.get(name, default)


def load_app_hooks(app) -> int:
    """Bind optional plugin before/after request hooks onto a Flask app inside create_app()."""
    global _hooks_bootstrapped, _current_plugin_id
    _hooks_bootstrapped = True
    bound = 0
    seen_ids: set[str] = set()
    failed: Dict[str, str] = {}
    hook_failures = app.extensions.setdefault("plugin_hook_failures", {})
    roots = list(_scan_plugin_dirs(include_bundled=True))
    all_dirs = [plugin_dir for root in roots if root.is_dir()
                for plugin_dir in sorted(root.iterdir()) if plugin_dir.is_dir()]
    available = _available_plugin_ids(all_dirs)
    for root in roots:
        for plugin_dir in sorted(root.iterdir()):
            if not plugin_dir.is_dir():
                continue
            manifest_path = plugin_dir / "plugin.json"
            if not manifest_path.is_file():
                continue
            plugin_id = plugin_dir.name
            previous_plugin = _current_plugin_id
            try:
                manifest = json.loads(manifest_path.read_text())
                plugin_id = manifest.get("id", plugin_dir.name)
                if plugin_id in seen_ids:
                    continue
                missing = _missing_requirements(manifest, available)
                if missing:
                    logger.info("Plugin %s is switched off: it needs %s", plugin_id, ", ".join(missing))
                    continue
                hook_cfg = manifest.get("app_hooks")
                if not isinstance(hook_cfg, dict):
                    continue
                seen_ids.add(plugin_id)
                mod_ref = hook_cfg.get("module")
                bind_fn_name = hook_cfg.get("bind_app") or hook_cfg.get("setup")
                if not mod_ref or not bind_fn_name:
                    continue
                _current_plugin_id = plugin_id
                mod = _load_plugin_module(plugin_id, plugin_dir, mod_ref, "app_hooks")
                fn = getattr(mod, bind_fn_name, None) if mod else None
                if callable(fn):
                    before_ids = {id(rule) for rule in app.url_map.iter_rules()}
                    fn(app)
                    added = [rule for rule in app.url_map.iter_rules()
                             if id(rule) not in before_ids]
                    record_plugin_endpoints(app, plugin_id, added)
                    bound += 1
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                failed[plugin_dir.name] = message
                bucket = hook_failures.setdefault(plugin_id, [])
                if message not in bucket:
                    bucket.append(message)
                logger.warning("Failed to bind app hooks for plugin %s: %s", plugin_dir.name, exc)
            finally:
                _current_plugin_id = previous_plugin
    app.extensions["plugin_app_hooks_failed"] = failed
    return bound


def get_installed_plugins() -> List[dict]:
    """Return list of installed plugin manifests with status, failed loads included."""
    out = list(_registry.values())
    for plugin_id, failed in _failed_plugins.items():
        if plugin_id not in _registry:
            out.append(failed)
    return out


def get_plugin(plugin_id: str) -> Optional[dict]:
    """Get a single installed plugin by ID."""
    return _registry.get(plugin_id)


def get_available_plugins() -> List[dict]:
    """Return plugins available in the catalog but not yet installed.

    Checks local catalog first, then merges in remote plugins (from GitHub)
    that aren't already listed locally. This ensures standalone/Pinokio
    installs see community plugins even without a mounted plugin-catalog volume.
    """
    installed_ids = set(_registry.keys())
    available = []
    local_ids = set()

    # 1. Local catalog (volume-mounted, used by multi-tenant hosts)
    if PLUGIN_CATALOG_DIR.is_dir():
        for d in sorted(PLUGIN_CATALOG_DIR.iterdir()):
            manifest_path = d / "plugin.json"
            if not d.name.endswith(('.removed', '.old')) and manifest_path.is_file():
                try:
                    manifest = json.loads(manifest_path.read_text())
                    pid = manifest.get("id", d.name)
                    local_ids.add(pid)
                    if pid not in installed_ids:
                        manifest["_catalog_path"] = str(d)
                        manifest["_source"] = "local"
                        manifest["_status"] = "available"
                        available.append(manifest)
                except Exception as e:
                    logger.warning(f"Failed to read catalog plugin {d.name}: {e}")

    # 2. Remote registry (GitHub) — only plugins not in local catalog
    remote = _fetch_remote_registry()
    for entry in remote:
        pid = entry.get("id", "")
        if pid and pid not in installed_ids and pid not in local_ids:
            entry["_source"] = "remote"
            entry["_status"] = "available"
            available.append(entry)

    for entry in available:
        entry["_connected"] = has_its_keys(entry)
    return available


def has_its_keys(manifest: dict) -> bool:
    """True when this account already holds every key the plugin needs: the service is in use here without the
    plugin (an own page, for example), so "Install" as the only word would say the opposite."""
    needed = manifest.get("requires_env")
    return bool(isinstance(needed, list) and needed
                and all(isinstance(n, str) and os.environ.get(n, "").strip() for n in needed))


def _fetch_remote_registry() -> List[dict]:
    """Fetch the remote plugin registry from GitHub. Cached for 5 minutes."""
    global _remote_registry_cache, _remote_registry_age
    import time

    now = time.time()
    if _remote_registry_cache is not None and (now - _remote_registry_age) < 300:
        return _remote_registry_cache

    try:
        resp = requests.get(REMOTE_REGISTRY_URL, timeout=REMOTE_FETCH_TIMEOUT)
        if resp.ok:
            data = resp.json()
            plugins = data.get("plugins", [])
            _remote_registry_cache = plugins
            _remote_registry_age = now
            logger.info(f"Remote plugin registry: {len(plugins)} plugin(s) fetched")
            return plugins
        else:
            logger.warning(f"Remote registry returned HTTP {resp.status_code}")
    except requests.ConnectionError:
        logger.debug("Remote plugin registry unreachable (offline mode)")
    except Exception as e:
        logger.warning(f"Failed to fetch remote plugin registry: {e}")

    return _remote_registry_cache or []


def _download_remote_plugin(plugin_id: str) -> Optional[Path]:
    """Download a plugin from the remote GitHub repo into a temp directory.

    Uses the GitHub zipball API to download just the plugin subdirectory.
    Returns the path to the extracted plugin directory, or None on failure.
    """
    # Download the repo archive for the main branch
    zip_url = f"{REMOTE_REPO_URL}/archive/refs/heads/main.zip"
    try:
        logger.info(f"Downloading plugin '{plugin_id}' from {REMOTE_REPO_URL}")
        resp = requests.get(zip_url, timeout=REMOTE_FETCH_TIMEOUT, stream=True)
        if not resp.ok:
            logger.error(f"Failed to download repo archive: HTTP {resp.status_code}")
            return None

        # Extract the specific plugin directory from the zip
        with zipfile.ZipFile(BytesIO(resp.content)) as zf:
            # Zip contains a top-level dir like "openvoiceui-plugins-main/"
            prefix = None
            for name in zf.namelist():
                parts = name.split("/")
                if len(parts) >= 2 and parts[1] == plugin_id:
                    if prefix is None:
                        prefix = parts[0]
                    break

            if prefix is None:
                logger.error(f"Plugin '{plugin_id}' not found in remote repo archive")
                return None

            # Extract plugin files to a temp directory
            tmp_dir = Path(tempfile.mkdtemp(prefix=f"plugin_{plugin_id}_"))
            plugin_prefix = f"{prefix}/{plugin_id}/"
            for member in zf.namelist():
                if member.startswith(plugin_prefix) and not member.endswith("/"):
                    # Strip the repo prefix to get the relative path within the plugin
                    rel_path = member[len(plugin_prefix):]
                    dest_file = tmp_dir / rel_path
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    dest_file.write_bytes(zf.read(member))

            # Verify it has a plugin.json
            if not (tmp_dir / "plugin.json").is_file():
                logger.error(f"Downloaded plugin '{plugin_id}' has no plugin.json")
                shutil.rmtree(str(tmp_dir))
                return None

            logger.info(f"Plugin '{plugin_id}' downloaded to {tmp_dir}")
            return tmp_dir

    except Exception as e:
        logger.error(f"Failed to download remote plugin '{plugin_id}': {e}")
        return None


# ── Lifecycle hooks ─────────────────────────────────────────────────────


def _get_username() -> str:
    """Derive the current username from env vars available in the container."""
    # Explicit override
    username = os.getenv("JAMBOT_USERNAME", "")
    if username:
        return username
    # CLIENT_NAME is set in every client's compose .env (e.g. "Test-dev", "Example")
    client_name = os.getenv("CLIENT_NAME", "")
    if client_name:
        return client_name.lower().replace(" ", "-")
    # Fallback: try container name pattern (openvoiceui-<user>)
    import socket
    hostname = socket.gethostname()
    if hostname.startswith("openvoiceui-"):
        return hostname[len("openvoiceui-"):]
    return ""


def _run_lifecycle_hook(manifest: dict, hook_name: str, config: dict = None) -> dict:
    """
    Run a plugin lifecycle hook (post_install or pre_uninstall).
    Calls the host provisioning service if the plugin requires a container.
    Returns {"ok": True} on success or {"ok": False, "error": "..."} on failure.
    """
    lifecycle = manifest.get("lifecycle", {})
    hook = lifecycle.get(hook_name, {})
    if not hook:
        return {"ok": True}

    if hook_name == "post_install" and hook.get("requires_container"):
        plugin_type = hook.get("provision", "")
        if not plugin_type:
            return {"ok": True}
        base = host_broker.broker_url()
        if not base:
            return {"ok": False, "error": host_broker.PROVISION_NOT_SETUP}
        username = _get_username()
        if not username:
            logger.warning("Cannot provision: unable to determine username")
            return {"ok": False, "error": "Cannot determine username for provisioning"}
        try:
            logger.info(f"Provisioning container: {plugin_type} for {username} (config: {bool(config)})")
            resp = requests.post(
                f"{base}/provision/{plugin_type}/{username}",
                json=config if config else None,
                headers={**({"Content-Type": "application/json"} if config else {}),
                         **_broker_headers(username)},
                timeout=PROVISION_TIMEOUT,
            )
            result = resp.json()
            if resp.ok and result.get("ok"):
                logger.info(f"Provisioned: {result}")
                return {"ok": True, "container": result.get("container"), "status": result.get("status")}
            else:
                error = result.get("error", f"HTTP {resp.status_code}")
                logger.error(f"Provisioning failed: {error}")
                return {"ok": False, "error": error}
        except requests.ConnectionError:
            logger.warning("Provisioning service not reachable. Container must be created manually.")
            return {"ok": True, "warning": "Provisioning service not available. Create hermes container manually."}
        except Exception as e:
            logger.error(f"Provisioning error: {e}")
            return {"ok": False, "error": str(e)}

    elif hook_name == "pre_uninstall" and hook.get("deprovision"):
        plugin_type = hook["deprovision"]
        base = host_broker.broker_url()
        if not base:
            return {"ok": False, "error": host_broker.PROVISION_NOT_SETUP}
        username = _get_username()
        if not username:
            return {"ok": True}
        try:
            logger.info(f"Deprovisioning container: {plugin_type} for {username}")
            resp = requests.post(
                f"{base}/deprovision/{plugin_type}/{username}",
                headers=_broker_headers(username),
                timeout=60,
            )
            logger.info(f"Deprovision result: {resp.json()}")
        except Exception as e:
            logger.warning(f"Deprovision error (non-blocking): {e}")
        return {"ok": True}

    return {"ok": True}


# ── Install / Uninstall ────────────────────────────────────────────────


_PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


def _copy_into(src: Path, root, dst) -> None:
    """Copy a plugin-shipped file (server-owned src) to `dst` under an agent-writable
    `root`, creating root and parents, with every component of dst walked no-follow."""
    Path(root).mkdir(parents=True, exist_ok=True)
    Anchored(root, dst).write_bytes(Path(src).read_bytes(), create_dirs=True)


def _workspace_folder_candidates() -> list:
    """Owned workspace folders: active gateway's add-on first, then the old order."""
    try:
        from app.plugins.hooks import WORKSPACE_FOLDERS
        providers = get_hook_providers(WORKSPACE_FOLDERS)
    except Exception:
        providers = []
    if not providers:
        try:
            from app.plugins.hooks import get_workspace_folders
            return list(get_workspace_folders())
        except Exception:
            return []
    # A profile resolver may know the active profile (including the default profile).
    # Only when that resolver is unavailable (or cannot name one) fall back to the
    # health helper; never merge two competing answers.
    active = None
    try:
        from app.admin.admin import _active_gateway_id as _profile_gateway_id
        active = _profile_gateway_id()
    except Exception:
        active = None
    if not isinstance(active, str) or not active.strip():
        try:
            from app.admin.health import _active_gateway_id as _health_gateway_id
            active = _health_gateway_id()
        except Exception:
            active = None
    active_ids = {active.strip()} if isinstance(active, str) and active.strip() else set()
    preferred, legacy, rest = [], [], []
    for provider in providers:
        if not isinstance(provider, dict):
            continue
        gateway_id = provider.get("gateway_id")
        try:
            owner = hook_provider_owner(WORKSPACE_FOLDERS, provider)
        except Exception:
            owner = None
        if (gateway_id in active_ids) or (not gateway_id and owner in active_ids):
            preferred.append(provider)
        elif provider.get("legacy_order") is True:
            legacy.append(provider)
        else:
            rest.append(provider)
    seen = set()
    out = []
    for provider in preferred + legacy + rest:
        for folder in provider.get("folders", ()):
            path = Path(folder)
            key = str(path)
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def _writable_lore_workspace() -> Optional[Path]:
    """First folder an installed add-on owns that is present and writable (no-follow probe)."""
    try:
        candidates = _workspace_folder_candidates()
    except Exception:
        candidates = []
    for candidate in candidates:
        try:
            if not candidate.is_dir():
                continue
            # no-follow probe: the workspace is agent-writable, a planted
            # `.plugin-write-test` symlink must not be touched through
            from app.files.safe_open import Anchored as _Anch
            test_file = _Anch(candidate, ".plugin-write-test")
            try:
                test_file.write_bytes(b"")
                test_file.unlink()
            except (OSError, PermissionError):
                continue
            return candidate
        except (OSError, PermissionError):
            continue
    return None


def _plugin_path(base: Path, plugin_id: str) -> Optional[Path]:
    """`base/plugin_id` only if plugin_id is a plain name that stays inside base.

    plugin_id arrives from the URL. `..` used to make uninstall rmtree the
    parent of PLUGIN_DIR (/app); a symlinked plugin dir would point it
    anywhere. Returns None for anything that is not one directory level below
    base after resolving symlinks."""
    if not isinstance(plugin_id, str) or not _PLUGIN_ID_RE.fullmatch(plugin_id) or ".." in plugin_id:
        return None
    candidate = base / plugin_id
    try:
        if candidate.resolve().parent != base.resolve():
            return None
    except OSError:
        return None
    return candidate


def install_plugin(plugin_id: str, config: dict = None) -> Optional[dict]:
    """Install a plugin from the local catalog or remote repo.

    Checks local catalog first. If not found, downloads from the remote
    GitHub repository. This allows standalone installs (Pinokio, Docker)
    to install community plugins without a mounted plugin-catalog volume.

    Args:
        config: Optional configuration dict (API keys, provider selection)
                passed through to the provisioning service for gateway plugins.
    """
    dest = _plugin_path(PLUGIN_DIR, plugin_id)
    if dest is None:
        return None  # not a valid plugin id
    if dest.exists():
        return None  # Already installed

    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)

    # Try local catalog first
    catalog_dir = PLUGIN_CATALOG_DIR / plugin_id
    remote_tmp = None
    if (catalog_dir / "plugin.json").is_file():
        shutil.copytree(str(catalog_dir), str(dest))
        logger.info(f"Plugin installed from local catalog: {plugin_id} → {dest}")
    else:
        # Fallback: download from remote repo
        remote_tmp = _download_remote_plugin(plugin_id)
        if remote_tmp is None:
            return None
        shutil.copytree(str(remote_tmp), str(dest))
        shutil.rmtree(str(remote_tmp))
        logger.info(f"Plugin installed from remote repo: {plugin_id} → {dest}")

    # Load manifest
    manifest = json.loads((dest / "plugin.json").read_text())

    # Run post_install lifecycle hook (container provisioning, etc.)
    hook_result = _run_lifecycle_hook(manifest, "post_install", config=config)
    if not hook_result.get("ok") and "error" in hook_result:
        logger.error(f"Post-install hook failed for {plugin_id}, rolling back")
        shutil.rmtree(str(dest))
        return {"_error": hook_result["error"]}

    manifest["_status"] = "installed_pending_restart"
    manifest["_path"] = str(dest)
    if hook_result.get("container"):
        manifest["_container"] = hook_result["container"]
        manifest["_container_status"] = hook_result.get("status", "unknown")
    if hook_result.get("warning"):
        manifest["_warning"] = hook_result["warning"]

    # Deploy lore/knowledge files at install time (same logic as load_plugins)
    lore = manifest.get("lore", {})
    if lore:
        workspace_dir = _writable_lore_workspace()
        if workspace_dir is not None:
            lore_dest = workspace_dir / plugin_id
            lore_count = 0
            for section_key in ("transcripts", "characters", "memories", "files"):
                for file_rel in lore.get(section_key, []):
                    src = dest / file_rel
                    rel_from_lore = file_rel[5:] if file_rel.startswith("lore/") else file_rel
                    dst = lore_dest / rel_from_lore
                    if src.is_file() and not dst.exists():
                        # the agent workspace is agent-writable: no-follow create (a dangling
                        # symlink planted at dst used to be written through by copy2)
                        _copy_into(src, workspace_dir, dst)
                        lore_count += 1
            if lore_count > 0:
                logger.info(f"Deployed {lore_count} lore files to workspace/{plugin_id}/")

    _registry[plugin_id] = manifest
    return manifest


def uninstall_plugin(plugin_id: str) -> bool:
    """Uninstall a plugin by removing its directory."""
    dest = _plugin_path(PLUGIN_DIR, plugin_id)
    if dest is None or not dest.is_dir():
        return False

    # If this plugin is in the switched-off list, prune it BEFORE removing
    # anything: a failed list write must leave the installed plugin untouched.
    was_disabled = plugin_id in _disabled_plugins
    if was_disabled:
        remaining = set(_disabled_plugins) - {plugin_id}
        try:
            _write_disabled_plugins(remaining)
        except Exception as exc:
            raise DisabledPluginsWriteError(
                f"could not save switched-off plugins after uninstalling {plugin_id}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

    # Run pre_uninstall lifecycle hook (container deprovisioning)
    manifest_path = dest / "plugin.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text())
            result = _run_lifecycle_hook(manifest, "pre_uninstall")
            if not result.get("ok"):
                logger.warning("Pre-uninstall hook for %s: %s", plugin_id, result["error"])
        except Exception as e:
            logger.warning(f"Pre-uninstall hook error for {plugin_id}: {e}")

    shutil.rmtree(str(dest))
    _registry.pop(plugin_id, None)
    _disabled_plugins.discard(plugin_id)
    _disabled_saved.pop(plugin_id, None)
    from app.connect.live_connections import forget_plugin
    forget_plugin(plugin_id)
    logger.info(f"Plugin uninstalled: {plugin_id}")
    return True


def _version_tuple(v) -> tuple:
    """Best-effort semver -> comparable tuple. Non-numeric parts sort low."""
    parts = []
    for chunk in str(v or "0").lstrip("vV").split("."):
        num = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts) or (0,)


def get_plugin_updates() -> List[dict]:
    """Version-diff each INSTALLED plugin against the catalog/registry (WO-5.1).

    Reuses the same local-catalog scan + remote GitHub registry the
    available-plugins view uses, but keyed on installed ids (which
    get_available_plugins deliberately excludes). No mutation, network best-effort
    (remote registry is 5-min cached). Returns one row per installed plugin:
      {id, name, installed_version, available_version, update_available, source}
    """
    # Build id -> available version map from local catalog + remote registry.
    avail_versions: Dict[str, dict] = {}
    if PLUGIN_CATALOG_DIR.is_dir():
        for d in sorted(PLUGIN_CATALOG_DIR.iterdir()):
            mp = d / "plugin.json"
            if mp.is_file():
                try:
                    m = json.loads(mp.read_text())
                    pid = m.get("id", d.name)
                    avail_versions[pid] = {"version": m.get("version", ""), "source": "local"}
                except Exception:
                    continue
    try:
        for entry in _fetch_remote_registry():
            pid = entry.get("id", "")
            if pid and pid not in avail_versions:
                avail_versions[pid] = {"version": entry.get("version", ""), "source": "remote"}
    except Exception as e:
        logger.debug(f"plugin update check: remote registry unavailable: {e}")

    rows = []
    for p in get_installed_plugins():
        pid = p.get("id")
        installed_v = p.get("version", "")
        av = avail_versions.get(pid)
        available_v = av["version"] if av else ""
        update_available = bool(
            available_v and _version_tuple(available_v) > _version_tuple(installed_v)
        )
        rows.append({
            "id": pid,
            "name": p.get("name", pid),
            "installed_version": installed_v,
            "available_version": available_v,
            "update_available": update_available,
            "source": av["source"] if av else "installed",
        })
    return rows


def update_plugin(plugin_id: str, config: dict = None) -> Optional[dict]:
    """Update an installed plugin to the catalog/registry version (WO-5.1).

    Soft, additive, NEVER-DELETE compliant: the existing plugin directory is
    RENAMED to a timestamped '<id>.old-<ts>' sidecar (never rmtree'd), then the
    normal install path runs to lay down the new version + re-run the post_install
    lifecycle hook. On any failure the rename is restored so the plugin is never
    left missing. Returns the new manifest, or {"_error": ...} on failure, or None
    if the plugin isn't installed.
    """
    dest = PLUGIN_DIR / plugin_id
    if not dest.exists():
        return None  # not installed — caller should use install_plugin

    from datetime import datetime as _dt
    ts = _dt.utcnow().strftime("%Y%m%dT%H%M%SZ")
    sidecar = dest.with_name(f"{plugin_id}.old-{ts}")
    try:
        dest.rename(sidecar)
    except Exception as e:
        logger.error(f"Plugin update: could not archive current {plugin_id}: {e}")
        return {"_error": f"could not archive current version: {e}"}

    # Drop the runtime registry entry so install_plugin's dest.exists() gate opens.
    prev_manifest = _registry.pop(plugin_id, None)
    try:
        result = install_plugin(plugin_id, config=config)
    except Exception as e:
        result = {"_error": str(e)}

    if not result or (isinstance(result, dict) and result.get("_error")):
        # Roll back — restore the archived version exactly as it was.
        if dest.exists():
            # partial install landed; move it aside so the restore is clean
            try:
                dest.rename(dest.with_name(f"{plugin_id}.failed-{ts}"))
            except Exception:
                pass
        try:
            sidecar.rename(dest)
            if prev_manifest is not None:
                _registry[plugin_id] = prev_manifest
            logger.info(f"Plugin update rolled back: {plugin_id}")
        except Exception as e:
            logger.error(f"Plugin update: rollback FAILED for {plugin_id}: {e}")
        err = (result or {}).get("_error", "plugin not found in catalog/registry") \
            if isinstance(result, dict) else "update failed"
        return {"_error": err}

    logger.info(f"Plugin updated: {plugin_id} (previous archived at {sidecar.name})")
    result["_updated_from"] = prev_manifest.get("version") if prev_manifest else None
    return result


def get_container_status(plugin_id: str) -> Optional[dict]:
    """Check container status for a plugin that requires infrastructure."""
    plugin = _registry.get(plugin_id)
    if not plugin:
        return None
    lifecycle = plugin.get("lifecycle", {})
    post_install = lifecycle.get("post_install", {})
    if not post_install.get("requires_container"):
        return None
    plugin_type = post_install.get("provision", "")
    base = host_broker.broker_url()
    if not base:
        return {"status": "not_configured", "error": host_broker.PROVISION_NOT_SETUP}
    username = _get_username()
    if not plugin_type or not username:
        return None
    try:
        resp = requests.get(f"{base}/status/{plugin_type}/{username}",
                            headers=_broker_headers(username), timeout=10)
        if resp.ok:
            return resp.json()
    except Exception:
        pass
    return {"status": "unknown", "error": "Provisioning service not reachable"}


# ── Plugin static files: face assets public, the rest owner-only (2026-11-27) ──
#
# app/factory.py lists '/plugins/' as an all-method public prefix because index.html loads a face
# plugin's script + CSS (the URLs /api/plugins/assets lists) BEFORE sign-in. This used to be a
# Flask static blueprint over the WHOLE plugin dir, so a logged-out GET read plugin.json, the
# plugin's Python source, its example character profiles and its lore transcripts (measured on
# two accounts). Now only the face assets are public: the files a `faces[]` entry names
# (script / css / preview) plus static-asset files inside the folders those files live in,
# never the plugin root itself, plus static-asset files in the add-on's `web/` folder: that is browser
# code by definition, and web/main.js imports from it before sign-in. Everything else answers the owner gate every other private
# read uses (app/pages/canvas.py::_private_canvas_api_denied: CANVAS_REQUIRE_AUTH off -> open; else
# the tenant agent key or a verified Clerk session). Files are opened no-follow beneath the
# plugin dir (app/files/safe_open.py::send_file_beneath).

_FACE_ASSET_KEYS = ("script", "css", "preview")
_FACE_FOLDER_EXTS = frozenset({
    ".js", ".mjs", ".css", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif",
    ".woff", ".woff2", ".ttf", ".otf",
})


def _norm_plugin_rel(rel) -> Optional[str]:
    """'a/./b' -> 'a/b'; None for anything that could climb or is not a plain relative path."""
    from app.files.safe_open import UnsafePath, split_rel
    try:
        return "/".join(split_rel(rel))
    except (UnsafePath, OSError, TypeError):
        return None


def face_public_paths(faces) -> tuple:
    """(exact public files, public folders) from a manifest's `faces` list.

    A folder is public only when it is a SUBFOLDER: a face file declared at the plugin root
    makes that one file public, never the root (which holds plugin.json, routes/, lore/)."""
    files, folders = set(), set()
    for face in faces if isinstance(faces, list) else []:
        if not isinstance(face, dict):
            continue
        for key in _FACE_ASSET_KEYS:
            rel = _norm_plugin_rel(face.get(key))
            if not rel:
                continue
            files.add(rel)
            if "/" in rel:
                folders.add(rel.rsplit("/", 1)[0])
    return frozenset(files), frozenset(folders)


def is_public_face_asset(rel: str, files, folders) -> bool:
    if rel in files:
        return True
    if rel.startswith("web/"):
        return Path(rel).suffix.lower() in _FACE_FOLDER_EXTS
    if "/" not in rel:
        return False
    folder = rel.rsplit("/", 1)[0]
    return folder in folders and Path(rel).suffix.lower() in _FACE_FOLDER_EXTS


def plugin_static_blueprint(plugin_id: str, plugin_dir, faces):
    """Blueprint serving GET /plugins/<plugin_id>/<path> (replaces static_folder=<plugin dir>)."""
    import mimetypes
    from flask import Blueprint, abort

    files, folders = face_public_paths(faces)
    root = str(plugin_dir)
    bp = Blueprint(f"plugin_static_{plugin_id}", plugin_id)

    @bp.route(f"/plugins/{plugin_id}/<path:filename>", methods=["GET"])
    def plugin_static(filename):
        rel = _norm_plugin_rel(filename)
        if rel is None:
            abort(404)
        if not is_public_face_asset(rel, files, folders):
            from app.pages.canvas import _private_canvas_api_denied
            denied = _private_canvas_api_denied(f"plugin file {plugin_id}/<non-face>")
            if denied:
                return denied
        from app.files.safe_open import send_file_beneath
        resp = send_file_beneath(root, rel, mimetype=mimetypes.guess_type(rel)[0] or "application/octet-stream")
        if resp is None:
            abort(404)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    return bp


# ── Plugin loading (Flask startup) ─────────────────────────────────────


def load_plugins(app, sock=None, include_bundled: bool = False):
    """Load plugins under the one URL-map lock, so a load cannot race off/on."""
    with _url_map_lock:
        return _load_plugins_locked(app, sock=sock, include_bundled=include_bundled)


def _load_plugins_locked(app, sock=None, include_bundled: bool = False):
    """
    Called at Flask startup. Scans PLUGIN_DIR (and BUNDLED_PLUGIN_DIR when
    include_bundled=True) and loads each plugin:
      - Registers Flask blueprints (or calls plugin register(app) hooks)
      - Registers optional WebSocket handlers when sock is provided
      - Copies canvas pages to runtime
      - Serves plugin static assets
      - Builds the plugin registry
    """
    global _plugins_loaded_roots, _loaded_registry_id, _current_plugin_id
    persisted_disabled = _read_disabled_plugins()
    _disabled_plugins.clear()
    _disabled_plugins.update(persisted_disabled)
    _disabled_saved.clear()
    _failed_plugins.clear()
    _plugin_pages.clear()
    scan_dirs: List[Path] = []
    seen_roots: set[str] = set()
    if include_bundled and BUNDLED_PLUGIN_DIR.is_dir():
        key = str(BUNDLED_PLUGIN_DIR.resolve())
        seen_roots.add(key)
        scan_dirs.append(BUNDLED_PLUGIN_DIR)

    try:
        PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        key = str(PLUGIN_DIR.resolve())
        if key not in seen_roots:
            seen_roots.add(key)
            scan_dirs.append(PLUGIN_DIR)
    except OSError as exc:
        # A read-only or foreign plugin dir must not stop the server from booting.
        logger.warning("Plugin system: cannot create %s (%s); user plugins skipped. "
                       "Set PLUGIN_DIR to a writable directory.", PLUGIN_DIR, exc)

    if include_bundled:
        _plugins_loaded_roots = (BUNDLED_PLUGIN_DIR, PLUGIN_DIR)
        _loaded_registry_id = id(_registry)

    if not scan_dirs:
        return 0

    count = 0
    seen_plugin_ids: set[str] = set()
    plugin_entries: List[Path] = []
    for root in scan_dirs:
        if root.is_dir():
            plugin_entries.extend(sorted(root.iterdir()))

    available_plugin_ids = _available_plugin_ids(
        [d for d in plugin_entries if d.is_dir()]
    )
    for plugin_dir in plugin_entries:
        if not plugin_dir.is_dir():
            continue
        manifest_path = plugin_dir / "plugin.json"
        if not manifest_path.is_file():
            continue

        previous_plugin = _current_plugin_id
        route_rule_ids_before = None
        route_rule_snapshot = None
        flask_snapshot = None
        added_pages = []
        reg_snapshot = None
        manifest = {}
        plugin_id = plugin_dir.name
        try:
            manifest = json.loads(manifest_path.read_text())
            plugin_id = manifest.get("id", plugin_dir.name)
            if plugin_id in seen_plugin_ids:
                continue
            seen_plugin_ids.add(plugin_id)
            missing = _missing_requirements(manifest, available_plugin_ids)
            if missing:
                logger.warning("Plugin %s is switched off: it needs %s",
                               plugin_id, ", ".join(missing))
                continue
            manifest["_path"] = str(plugin_dir)
            manifest["_status"] = "active"
            _current_plugin_id = plugin_id
            reg_snapshot = _snapshot_runtime_registrations()
            route_rule_snapshot = _snapshot_url_rules(app)
            route_rule_ids_before = {
                id(rule)
                for bucket in route_rule_snapshot.values()
                for rule in bucket
            }
            flask_snapshot = _snapshot_flask_state(app)
            page_names = set()
            for page_entry in manifest.get("pages", []):
                page_file = page_entry.get("file") if isinstance(page_entry, dict) else page_entry
                if page_file:
                    page_names.add(Path(page_file).name)
            for page_name in manifest.get("default_pages") or []:
                if isinstance(page_name, str) and page_name:
                    page_names.add(Path(page_name).name)
            if page_names:
                _plugin_pages[plugin_id] = page_names

            # ── Register Flask blueprints / register callbacks ──
            modules = []
            for route_entry in manifest.get("routes", []):
                module_rel = route_entry.get("module")
                bp_name = route_entry.get("blueprint")
                reg_name = route_entry.get("register")
                url_prefix = route_entry.get("url_prefix")
                if module_rel and reg_name:
                    mod = _load_plugin_module(plugin_id, plugin_dir, module_rel, reg_name)
                    if mod is None:
                        continue
                    modules.append(mod)
                    reg_fn = getattr(mod, reg_name, None)
                    if callable(reg_fn):
                        reg_fn(app)
                        logger.info(f"[Plugin:{plugin_id}] Ran register hook: {reg_name}")
                elif module_rel and bp_name:
                    mod = _load_plugin_module(plugin_id, plugin_dir, module_rel, bp_name)
                    if mod is None:
                        continue
                    modules.append(mod)
                    bp = getattr(mod, bp_name, None)
                    if bp is not None and bp.name not in app.blueprints:
                        if url_prefix:
                            app.register_blueprint(bp, url_prefix=url_prefix)
                        else:
                            app.register_blueprint(bp)
                        logger.info(f"[Plugin:{plugin_id}] Registered blueprint: {bp_name}")

            # ── Apply rate limits the plugin declares for its own endpoints ──
            rate_limits = manifest.get("rate_limits")
            if rate_limits:
                from app.safety.rate_limits import apply_plugin_rate_limits
                apply_plugin_rate_limits(app, plugin_id, rate_limits)

            # ── Register optional WebSocket handlers ──
            if sock is not None:
                for sock_entry in manifest.get("sockets", []):
                    module_ref = sock_entry.get("module")
                    reg_name = sock_entry.get("register")
                    if module_ref and reg_name:
                        mod = _load_plugin_module(plugin_id, plugin_dir, module_ref, reg_name)
                        if mod is None:
                            continue
                        modules.append(mod)
                        reg_fn = getattr(mod, reg_name, None)
                        if callable(reg_fn):
                            reg_fn(sock)
                            logger.info(f"[Plugin:{plugin_id}] Registered socket: {reg_name}")

            # ── Copy canvas pages to runtime ──
            from app.files.paths import CANVAS_PAGES_DIR
            for page_entry in manifest.get("pages", []):
                page_file = page_entry.get("file")
                if page_file:
                    src = plugin_dir / page_file
                    dst = CANVAS_PAGES_DIR / Path(page_file).name
                    if src.is_file() and not dst.exists():
                        _copy_into(src, CANVAS_PAGES_DIR, dst)   # canvas-pages: no-follow create
                        logger.info(f"[Plugin:{plugin_id}] Copied page: {Path(page_file).name}")
                        # Browser-storage rule (app/pages/canvas_storage_guard.py): plugin pages
                        # are platform-shipped and the plugin already runs its own Python in this
                        # process, so the copy is SCANNED AND WARNED, not refused - refusing would
                        # leave a half-installed plugin (routes registered, page missing). The
                        # finding ([probation]) is logged and listed at
                        # /api/canvas/storage-findings; it is not pushed to the tenant agent,
                        # because the fix belongs in the plugin repo, not the tenant's copy.
                        try:
                            from app.pages.canvas_storage_findings import record_scan
                            record_scan(Path(page_file).name,
                                        Anchored(CANVAS_PAGES_DIR, dst).read_bytes(max_bytes=8 * 1024 * 1024),
                                        source=f'plugin:{plugin_id}', notify_agent=False)
                        except Exception as e:
                            logger.warning(f"[Plugin:{plugin_id}] Browser-storage scan failed: {e}")
                        # Register in manifest so icon meta tag gets extracted
                        try:
                            from app.pages.canvas import add_page_to_manifest
                            page_name = Path(page_file).name
                            title = page_entry.get("title", Path(page_file).stem.replace('-', ' ').title())
                            _dst = Anchored(CANVAS_PAGES_DIR, dst)
                            content = _dst.read_text(errors='ignore', max_bytes=8 * 1024 * 1024)[:2048] if _dst.is_file() else ''
                            add_page_to_manifest(page_name, title, content=content)
                            added_pages.append(page_name)
                            logger.info(f"[Plugin:{plugin_id}] Registered {page_name} in manifest")
                        except Exception as e:
                            logger.warning(f"[Plugin:{plugin_id}] Manifest registration failed: {e}")

            # ── Serve face scripts + CSS and the web/ folder as static assets under /plugins/<id>/ ──
            faces = manifest.get("faces", [])
            if faces or (plugin_dir / "web").is_dir():
                app.register_blueprint(plugin_static_blueprint(plugin_id, plugin_dir, faces))
                logger.info(f"[Plugin:{plugin_id}] Static assets at /plugins/{plugin_id}/ "
                            f"(face assets and web/ public, rest of the plugin dir owner-only)")

            # ── Copy example profiles (only if they don't exist yet) ──
            profiles_dir = Path("/app/runtime/profiles")
            if profiles_dir.is_dir():
                for profile_rel in manifest.get("profiles", []):
                    src = plugin_dir / profile_rel
                    dst = profiles_dir / Path(profile_rel).name
                    if src.is_file() and not dst.exists():
                        _copy_into(src, profiles_dir, dst)
                        logger.info(f"[Plugin:{plugin_id}] Copied profile: {Path(profile_rel).name}")

            # ── Deploy lore/knowledge files to an add-on workspace ──
            # Plugins can ship agent knowledge (transcripts, character profiles,
            # memories, world-building) that gets copied into a workspace an
            # installed add-on owns so agents can read them. Deployed to
            # workspace/<plugin_id>/ to avoid collisions between plugins. Uses
            # cp -n semantics (no overwrite).
            #
            # The workspace mount may be read-only from OVU's perspective, so we
            # try the folders installed add-ons own in their preference order.
            # The plugin dir itself at /app/plugins/<id>/lore/ is always readable
            # by the agent via the shared skills mount or direct workspace symlink.
            lore = manifest.get("lore", {})
            if lore:
                workspace_dir = _writable_lore_workspace()

                if workspace_dir:
                    lore_dest = workspace_dir / plugin_id
                    lore_count = 0
                    for section_key in ("transcripts", "characters", "memories", "files"):
                        for file_rel in lore.get(section_key, []):
                            src = plugin_dir / file_rel
                            rel_from_lore = file_rel[5:] if file_rel.startswith("lore/") else file_rel
                            dst = lore_dest / rel_from_lore
                            if src.is_file() and not dst.exists():
                                try:
                                    _copy_into(src, workspace_dir, dst)   # no-follow create
                                    lore_count += 1
                                except (OSError, PermissionError) as e:
                                    logger.warning(f"[Plugin:{plugin_id}] Cannot copy lore file {file_rel}: {e}")
                    if lore_count > 0:
                        logger.info(f"[Plugin:{plugin_id}] Deployed {lore_count} lore files to {lore_dest}")
                else:
                    logger.info(f"[Plugin:{plugin_id}] Lore available at /app/plugins/{plugin_id}/lore/ (workspace not writable)")

            if manifest.get("connection") is not None:
                from app.connect.live_connections import register_plugin
                register_plugin(plugin_id, manifest["connection"], modules)

            added_rules = [rule for rule in app.url_map.iter_rules()
                           if id(rule) not in route_rule_ids_before]
            prefixes = (f"/plugins/{plugin_id}/", f"/plugins/{plugin_dir.name}/")
            path_rules = [rule for rule in app.url_map.iter_rules()
                          if any(rule.rule.startswith(prefix) for prefix in prefixes)]
            loaded_rules = added_rules + path_rules
            record_plugin_endpoints(app, plugin_id, loaded_rules)
            disabled_eps = app.extensions.get("_disabled_plugin_endpoints")
            if disabled_eps:
                # A plugin that failed earlier left its endpoints disabled; a
                # load that succeeds now puts those routes back in service.
                for rule in loaded_rules:
                    disabled_eps.discard(rule.endpoint)
            _registry[plugin_id] = manifest
            if plugin_id in persisted_disabled:
                _disabled_saved[plugin_id] = _switch_off_plugin_runtime(app, plugin_id)
                manifest["_status"] = "disabled"
                logger.info(
                    f"[Plugin:{plugin_id}] Loaded from the switched-off list (v{manifest.get('version', '?')})"
                )
            else:
                logger.info(f"[Plugin:{plugin_id}] Loaded successfully (v{manifest.get('version', '?')})")
            count += 1

        except Exception as e:
            message = f"{type(e).__name__}: {e}"
            if reg_snapshot is not None:
                _restore_runtime_registrations(reg_snapshot)
            if flask_snapshot is not None:
                _restore_flask_state(app, flask_snapshot)
            if route_rule_snapshot is not None:
                _rollback_plugin_routes(app, plugin_id, route_rule_snapshot)
            for page_name in added_pages:
                try:
                    from app.pages.canvas import remove_page_from_manifest
                    remove_page_from_manifest(page_name)
                except Exception as rollback_exc:
                    logger.warning("[Plugin:%s] Page rollback failed for %s: %s",
                                   plugin_id, page_name, rollback_exc)
            _registry.pop(plugin_id, None)
            try:
                from app.talk.gateway_manager import gateway_manager
                gateway_manager.deactivate_plugin(plugin_id)
            except Exception:
                logger.exception("[Plugin:%s] Gateway rollback failed", plugin_id)
            failed_entry = dict(manifest) if isinstance(manifest, dict) else {}
            failed_entry.update({
                "id": plugin_id,
                "name": failed_entry.get("name") or plugin_dir.name,
                "_status": "failed",
                "_error": message,
                "reason": message,
            })
            _failed_plugins[plugin_id] = failed_entry
            logger.error(f"Failed to load plugin {plugin_dir.name}: {e}")
        finally:
            _current_plugin_id = previous_plugin

    _install_disable_guard(app)
    logger.info(f"Plugin system: {count} plugin(s) loaded from {PLUGIN_DIR}")


# ── Plugin config read/write (proxy to provisioning service) ──────────


def get_plugin_config(plugin_id: str) -> Optional[dict]:
    """Read current configuration from a gateway plugin via provisioning service."""
    plugin = _registry.get(plugin_id)
    if not plugin:
        return None
    lifecycle = plugin.get("lifecycle", {})
    post_install = lifecycle.get("post_install", {})
    if not post_install.get("requires_container"):
        return None

    plugin_type = post_install.get("provision", "")
    base = host_broker.broker_url()
    if not base:
        return {"ok": False, "error": host_broker.PROVISION_NOT_SETUP}
    username = _get_username()
    if not plugin_type or not username:
        return None

    try:
        resp = requests.get(
            f"{base}/config/{plugin_type}/{username}",
            headers=_broker_headers(username),
            timeout=10,
        )
        if resp.ok:
            return resp.json()
    except Exception as e:
        logger.error(f"Failed to read config for {plugin_id}: {e}")
    return None


def update_plugin_config(plugin_id: str, config: dict) -> dict:
    """Update configuration for an installed gateway plugin. Restarts container."""
    plugin = _registry.get(plugin_id)
    if not plugin:
        return {"ok": False, "error": "Plugin not installed"}
    lifecycle = plugin.get("lifecycle", {})
    post_install = lifecycle.get("post_install", {})
    if not post_install.get("requires_container"):
        return {"ok": False, "error": "Plugin doesn't use containers"}

    plugin_type = post_install.get("provision", "")
    base = host_broker.broker_url()
    if not base:
        return {"ok": False, "error": host_broker.PROVISION_NOT_SETUP}
    username = _get_username()
    if not plugin_type or not username:
        return {"ok": False, "error": "Cannot determine username"}

    try:
        resp = requests.put(
            f"{base}/config/{plugin_type}/{username}",
            json=config,
            headers={"Content-Type": "application/json", **_broker_headers(username)},
            timeout=PROVISION_TIMEOUT,
        )
        return resp.json()
    except requests.ConnectionError:
        return {"ok": False, "error": "Provisioning service not reachable"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
