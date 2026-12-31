"""General hooks a plugin fills without core naming the plugin.

Every provider is ONE plain dict with the fixed keys below. Any other shape,
unknown/missing key or wrong value type is refused at registration; the error
names the plugin and the key.

``page_routes``: ``id`` (str), ``bind`` (callable(app), adding only this
provider's routes). Optional ``public_exact`` and ``ws_origin_paths`` (lists of
exact paths), ``public_prefixes`` (list), ``cors_origins`` (list).
  - A prefix starts and ends with "/" and has a real part.
  - Origins are exact ``https://host[:port]`` only, no "*" and no pattern.
  - At bind, the Rule objects the provider added are remembered; public_exact,
    public_prefixes and ws_origin_paths only choose among those own rules.
    Core gates test request.url_rule against them, so an add-on prefix never
    opens a core route or an address with no matched rule.
  - A core route registered later with the same path as an add-on rule is
    reported as a hook error of that add-on by finalize_page_routes(app), called
    at the end of main.py, and that rule's opening is dropped.
  - A bind failing halfway is shown in the admin plugin list, not only logged.

``agent_capabilities``: ``gateway_id`` (str), ``capabilities`` (list/tuple/set
of strings such as streaming, steer, sessions, tool-events, config-rpc, reset,
fast-lane).

``gateway_hints``: ``gateway_id`` (str), ``hint`` (callable(kind, name="") ->
str). Core asks only the providers of the gateway it is talking to, so one
add-on never answers for another.

``key_destinations``: ``id`` (str); optional ``label``, ``env_file``,
``service``, ``container_name`` (str), ``model_config`` (dict). For later:
``env_file`` is a plain file name, no "/" and no "..". ``model_config`` has
``provider_type`` (str) and optional ``default`` (bool), ``read`` and ``write``
(callables), for a destination that owns model selection and provider models.

``instructions_folders``: ``scope`` (str); optional ``label``, ``folder``
(path), ``gateway_id`` (str), ``installed`` (callable), ``files`` (dict id ->
dict with ``path`` and optional ``label``, ``description``, ``hot_reload``).
For later: a file must lie below the folder it names, links not followed (use
``app/files/safe_open.py``).

``health_checks``: ``name`` (str), ``check`` (callable); optional
``gateway_id`` (str) and ``default_host`` (str).

``workspace_folders``: ``id`` (str), ``folders`` (non-empty list of paths);
optional ``label`` (str), ``gateway_id`` (str: the gateway this folder belongs
to) and ``legacy_order`` (bool: keep the old Agent-first order when no active
gateway matches). Folders a plugin owns, in preference order.

``admin_actions``: ``name`` (str), ``handler`` (callable); optional
``description`` (str). Core lists actions and runs one only after its own
signed-in admin check, never the add-on's. A handler may take no argument or
one plain dict body; a handler exception is logged and answered as a generic
500 without taking the app down.

page_routes, agent_capabilities, instructions_folders, admin_actions,
key_destinations, health_checks and workspace_folders are connected now.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

from app.plugins import plugins as _plugins

logger = logging.getLogger(__name__)

PAGE_ROUTES = "page_routes"
AGENT_CAPABILITIES = "agent_capabilities"
GATEWAY_HINTS = "gateway_hints"
KEY_DESTINATIONS = "key_destinations"
INSTRUCTIONS_FOLDERS = "instructions_folders"
HEALTH_CHECKS = "health_checks"
WORKSPACE_FOLDERS = "workspace_folders"
ADMIN_ACTIONS = "admin_actions"
HOOK_NAMES = frozenset({PAGE_ROUTES, AGENT_CAPABILITIES, GATEWAY_HINTS,
                        KEY_DESTINATIONS, INSTRUCTIONS_FOLDERS, HEALTH_CHECKS,
                        WORKSPACE_FOLDERS, ADMIN_ACTIONS})


class HookShapeError(ValueError):
    """A hook provider is not the one fixed plain-dict shape for its hook."""


def _providers(name):
    return _plugins.get_hook_providers(name)


# --- fixed shapes ----------------------------------------------------------

def _error(name, plugin, key, detail):
    where = f"plugin {plugin or '<unknown>'}"
    if key:
        where += f" provider key {key!r}"
    return HookShapeError(f"{where}: {name} {detail}")


def _keys(name, p, required, optional, plugin, key):
    for extra in sorted(set(p) - set(required) - set(optional), key=str):
        raise _error(name, plugin, key, f"has unknown key {extra!r}")
    for needed in required:
        if needed not in p:
            raise _error(name, plugin, key, f"is missing key {needed!r}")


def _is_str(v):
    return isinstance(v, str) and bool(v.strip()) and v.strip() == v


def _is_path(v):
    return isinstance(v, (str, Path)) and bool(str(v).strip())


def _is_str_list(v):
    return isinstance(v, (list, tuple)) and all(_is_str(x) for x in v)


def _is_str_set(v):
    return isinstance(v, (list, tuple, set, frozenset)) and all(_is_str(x) for x in v)


def _check_fields(name, p, required, optional, checks, plugin, key):
    _keys(name, p, required, optional, plugin, key)
    for field, (ok, what) in checks.items():
        if field in p and not ok(p[field]):
            raise _error(name, plugin, key, f"key {field!r} {what}")


_STR = (_is_str, "must be a non-empty string")
_PATH = (_is_path, "must be a path")
_CALL = (callable, "must be callable")
_STRS = (_is_str_list, "must be a list of strings")
_STRCOLL = (_is_str_set, "must be a list of strings")


def _is_exact_path(value):
    if not value.startswith("/") or value.startswith("//") or any(c in value for c in "?#*"):
        return False
    inner = value[1:-1] if len(value) > 1 and value.endswith("/") else value[1:]
    return bool(inner) and all(p and p not in (".", "..") for p in inner.split("/"))


def _is_prefix(value):
    if not value.startswith("/") or not value.endswith("/") or len(value) < 2:
        return False
    inner = value[1:-1]
    return (bool(inner) and not any(c in value for c in "?#*")
            and all(p and p not in (".", "..") for p in inner.split("/")))


def _is_https_origin(value):
    if (not value.startswith("https://") or value.strip() != value
            or any(c in value for c in "*?^$()[]{}|\\+")):
        return False
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname
    if (parts.scheme != "https" or not host or parts.username is not None
            or parts.password is not None or parts.path or parts.query or parts.fragment
            or value != f"https://{parts.netloc}" or parts.netloc.endswith(":")
            or (port is not None and not 1 <= port <= 65535)
            or ":" in host or host.startswith(".") or host.endswith(".") or ".." in host):
        return False
    return all(re.fullmatch(r"[A-Za-z0-9-]+", label) for label in host.split("."))


def _validate_page_routes(p, plugin, key):
    _check_fields(PAGE_ROUTES, p, ("id", "bind"),
                  ("public_exact", "public_prefixes", "ws_origin_paths", "cors_origins"),
                  {"id": _STR, "bind": _CALL, "public_exact": _STRS,
                   "public_prefixes": _STRS, "ws_origin_paths": _STRS,
                   "cors_origins": _STRS}, plugin, key)
    for field in ("public_exact", "ws_origin_paths"):
        for value in p.get(field, ()):
            if not _is_exact_path(value):
                raise _error(PAGE_ROUTES, plugin, key, f"key {field!r} has invalid path {value!r}")
    for value in p.get("public_prefixes", ()):
        if not _is_prefix(value):
            raise _error(PAGE_ROUTES, plugin, key, f"key 'public_prefixes' has invalid prefix {value!r}")
    for value in p.get("cors_origins", ()):
        if not _is_https_origin(value):
            raise _error(PAGE_ROUTES, plugin, key, f"key 'cors_origins' has invalid origin {value!r}")


def _validate_agent_capabilities(p, plugin, key):
    _check_fields(AGENT_CAPABILITIES, p, ("gateway_id", "capabilities"), (),
                  {"gateway_id": _STR, "capabilities": _STRCOLL}, plugin, key)


def _validate_gateway_hints(p, plugin, key):
    _check_fields(GATEWAY_HINTS, p, ("gateway_id", "hint"), (),
                  {"gateway_id": _STR, "hint": _CALL}, plugin, key)


def _is_path_list(v):
    return isinstance(v, (list, tuple)) and bool(v) and all(_is_path(x) for x in v)


def _validate_key_destinations(p, plugin, key):
    fields = ("id", "label", "env_file", "service", "container_name")
    _check_fields(KEY_DESTINATIONS, p, ("id",),
                  (*fields[1:], "model_config"),
                  {field: _STR for field in fields}
                  | {"model_config": (lambda v: isinstance(v, dict), "must be a dict")},
                  plugin, key)
    env_file = p.get("env_file")
    if env_file is not None and ("/" in env_file or ".." in env_file or env_file in (".", "..")):
        raise _error(KEY_DESTINATIONS, plugin, key,
                     "key 'env_file' must be a plain file name, no '/' and no '..'")
    mc = p.get("model_config")
    if mc is None:
        return
    allowed = ("provider_type", "default", "read", "write")
    for extra in sorted(set(mc) - set(allowed), key=str):
        raise _error(KEY_DESTINATIONS, plugin, key,
                     f"key 'model_config' has unknown key {extra!r}")
    if "provider_type" not in mc:
        raise _error(KEY_DESTINATIONS, plugin, key,
                     "key 'model_config' is missing key 'provider_type'")
    checks = {"provider_type": _STR,
              "default": (lambda v: isinstance(v, bool), "must be a bool"),
              "read": _CALL, "write": _CALL}
    for field, (ok, what) in checks.items():
        if field in mc and not ok(mc[field]):
            raise _error(KEY_DESTINATIONS, plugin, key,
                         f"key 'model_config' {field!r} {what}")


def _validate_instructions_folders(p, plugin, key):
    _check_fields(INSTRUCTIONS_FOLDERS, p, ("scope",),
                  ("label", "folder", "gateway_id", "installed", "files"),
                  {"scope": _STR, "label": _STR, "folder": _PATH, "gateway_id": _STR,
                   "installed": _CALL, "files": (lambda v: isinstance(v, dict), "must be a dict")},
                  plugin, key)
    for file_id, meta in p.get("files", {}).items():
        if not _is_str(file_id):
            raise _error(INSTRUCTIONS_FOLDERS, plugin, key, "key 'files' ids must be non-empty strings")
        if not isinstance(meta, dict):
            raise _error(INSTRUCTIONS_FOLDERS, plugin, key,
                         f"key 'files' entry {file_id!r} must be a plain dict")
        for extra in sorted(set(meta) - {"path", "label", "description", "hot_reload"}, key=str):
            raise _error(INSTRUCTIONS_FOLDERS, plugin, key,
                         f"key 'files' entry {file_id!r} has unknown key {extra!r}")
        if "path" not in meta:
            raise _error(INSTRUCTIONS_FOLDERS, plugin, key,
                         f"key 'files' entry {file_id!r} is missing key 'path'")
        checks = {"path": _PATH, "label": (lambda v: isinstance(v, str), "must be a string"),
                  "description": (lambda v: isinstance(v, str), "must be a string"),
                  "hot_reload": (lambda v: isinstance(v, bool), "must be a bool")}
        for field, (ok, what) in checks.items():
            if field in meta and not ok(meta[field]):
                raise _error(INSTRUCTIONS_FOLDERS, plugin, key,
                             f"key 'files' entry {file_id!r} {field!r} {what}")


def _validate_health_checks(p, plugin, key):
    _check_fields(HEALTH_CHECKS, p, ("name", "check"),
                  ("gateway_id", "default_host"),
                  {"name": _STR, "check": _CALL, "gateway_id": _STR,
                   "default_host": _STR}, plugin, key)


def _validate_workspace_folders(p, plugin, key):
    _check_fields(WORKSPACE_FOLDERS, p, ("id", "folders"),
                  ("label", "gateway_id", "legacy_order"),
                  {"id": _STR, "folders": (_is_path_list, "must be a non-empty list of paths"),
                   "label": _STR, "gateway_id": _STR,
                   "legacy_order": (lambda v: isinstance(v, bool), "must be a bool")},
                  plugin, key)


def _validate_admin_actions(p, plugin, key):
    _check_fields(ADMIN_ACTIONS, p, ("name", "handler"), ("description",),
                  {"name": _STR, "handler": _CALL, "description": _STR}, plugin, key)


_VALIDATORS = {
    PAGE_ROUTES: _validate_page_routes,
    AGENT_CAPABILITIES: _validate_agent_capabilities,
    GATEWAY_HINTS: _validate_gateway_hints,
    KEY_DESTINATIONS: _validate_key_destinations,
    INSTRUCTIONS_FOLDERS: _validate_instructions_folders,
    HEALTH_CHECKS: _validate_health_checks,
    WORKSPACE_FOLDERS: _validate_workspace_folders,
    ADMIN_ACTIONS: _validate_admin_actions,
}


def validate_provider(name, provider, plugin=None, key=None):
    """Refuse anything but the hook's fixed plain-dict shape; names plugin and key."""
    validator = _VALIDATORS.get(name)
    if validator is None:
        return
    if not isinstance(provider, dict):
        raise _error(name, plugin, key, f"provider must be a plain dict, not {type(provider).__name__}")
    validator(provider, plugin, key)


# --- page routes -----------------------------------------------------------

_PAGE_FIELDS = ("public_exact", "public_prefixes", "ws_origin_paths", "cors_origins")


def _check_openings(provider, added, before, label):
    for field in ("public_exact", "ws_origin_paths"):
        for path in provider.get(field, ()):
            if path not in added:
                why = "is a route of the core" if path in before else "was not added by this provider"
                raise HookShapeError(f"plugin {label}: page_routes key {field!r} path {path!r} {why}")
    for prefix in provider.get("public_prefixes", ()):
        core = sorted(rule for rule in before if rule.startswith(prefix))
        if core:
            raise HookShapeError(f"plugin {label}: page_routes key 'public_prefixes' prefix "
                                 f"{prefix!r} covers core route {core[0]!r}")
        if not any(rule.startswith(prefix) for rule in added):
            raise HookShapeError(f"plugin {label}: page_routes key 'public_prefixes' prefix "
                                 f"{prefix!r} covers no route this provider added")


def bind_page_routes(app):
    """Bind page_routes providers and remember the Rule objects each one added."""
    done = app.extensions.setdefault("_plugin_page_routes_bound", set())
    failed = app.extensions.setdefault("plugin_page_routes_failed", {})
    hook_failures = app.extensions.setdefault("plugin_hook_failures", {})
    records = app.extensions.setdefault("_plugin_page_routes_records", {})
    all_owned_ids = app.extensions.setdefault("_plugin_page_routes_all_rule_ids", set())
    active = app.extensions.get("plugin_page_routes")
    if not isinstance(active, dict):
        active = {field: [] for field in _PAGE_FIELDS}
        app.extensions["plugin_page_routes"] = active
    bound = 0
    for provider in _providers(PAGE_ROUTES):
        provider_id = provider["id"]
        if provider_id in done:
            continue
        before_rules = list(app.url_map.iter_rules())
        before_ids = {id(rule) for rule in before_rules}
        before = {rule.rule for rule in before_rules}
        owner = _plugins.hook_provider_owner(PAGE_ROUTES, provider)
        try:
            provider["bind"](app)
            added_rules = [rule for rule in app.url_map.iter_rules() if id(rule) not in before_ids]
            all_owned_ids.update(id(rule) for rule in added_rules)
            if owner:
                _plugins.record_plugin_endpoints(app, owner, added_rules)
            added_paths = {rule.rule for rule in added_rules}
            _check_openings(provider, added_paths, before, owner or provider_id)
            exact = set(provider.get("public_exact", ()))
            prefixes = tuple(provider.get("public_prefixes", ()))
            ws_paths = set(provider.get("ws_origin_paths", ()))
            open_rules = [
                rule for rule in added_rules
                if rule.rule in exact or any(rule.rule.startswith(prefix) for prefix in prefixes)
            ]
            ws_rules = [rule for rule in added_rules if rule.rule in ws_paths]
            records[provider_id] = {
                "id": provider_id,
                "label": owner or provider_id,
                "rules": tuple(added_rules),
                "open_ids": {id(rule) for rule in open_rules},
                "ws_ids": {id(rule) for rule in ws_rules},
            }
            for field in _PAGE_FIELDS:
                for value in provider.get(field, ()):
                    if value not in active[field]:
                        active[field].append(value)
            done.add(provider_id)
            bound += 1
        except Exception as exc:
            partial = [rule for rule in app.url_map.iter_rules() if id(rule) not in before_ids]
            all_owned_ids.update(id(rule) for rule in partial)
            if owner:
                _plugins.record_plugin_endpoints(app, owner, partial)
            message = f"{type(exc).__name__}: {exc}"
            failed[provider_id] = message
            bucket = hook_failures.setdefault(owner or provider_id, [])
            if message not in bucket:
                bucket.append(message)
            logger.warning("Page routes hook %s failed: %s", provider_id, exc)
    return bound


def _page_route_records(app):
    records = app.extensions.get("_plugin_page_routes_records")
    return records if isinstance(records, dict) else {}


def page_route_rule_opens_public(app, rule):
    """True only when this matched Rule is one a provider added and chose to open."""
    if rule is None:
        return False
    rule_id = id(rule)
    return any(rule_id in record.get("open_ids", ())
               for record in _page_route_records(app).values())


def page_route_rule_checks_ws_origin(app, rule):
    """True only when this matched Rule is one a provider added for ws origin checks."""
    if rule is None:
        return False
    rule_id = id(rule)
    return any(rule_id in record.get("ws_ids", ())
               for record in _page_route_records(app).values())


def finalize_page_routes(app):
    """Report add-on rules also registered by core; drop the opening of those rules."""
    records = _page_route_records(app)
    if not records:
        return 0
    failed = app.extensions.setdefault("plugin_page_routes_failed", {})
    hook_failures = app.extensions.setdefault("plugin_hook_failures", {})
    owned_ids = set(app.extensions.get("_plugin_page_routes_all_rule_ids", ()))
    for record in records.values():
        owned_ids.update(id(rule) for rule in record["rules"])
    current_rules = list(app.url_map.iter_rules())
    colliding = {}
    for provider_id, record in records.items():
        messages = []
        seen_paths = set()
        for rule in record["rules"]:
            if rule.rule in seen_paths:
                continue
            if not any(other.rule == rule.rule and id(other) not in owned_ids
                       for other in current_rules):
                continue
            seen_paths.add(rule.rule)
            messages.append(
                f"plugin {record['label']}: page_routes route {rule.rule!r} "
                f"is also a route of the core; opening dropped"
            )
        if seen_paths:
            for rule in record["rules"]:
                if rule.rule in seen_paths:
                    rule_id = id(rule)
                    record["open_ids"].discard(rule_id)
                    record["ws_ids"].discard(rule_id)
            colliding[provider_id] = messages
    for provider_id, messages in colliding.items():
        label = records[provider_id]["label"]
        failed[provider_id] = "; ".join(messages)
        bucket = hook_failures.setdefault(label, [])
        for message in messages:
            if message not in bucket:
                bucket.append(message)
        logger.warning("Page routes hook %s collides with core: %s", provider_id, "; ".join(messages))
    return sum(len(messages) for messages in colliding.values())


def _page_routes_meta(app):
    meta = app.extensions.get("plugin_page_routes")
    return meta if isinstance(meta, dict) else {field: [] for field in _PAGE_FIELDS}


def page_route_public_paths(app):
    meta = _page_routes_meta(app)
    return frozenset(meta["public_exact"]), tuple(sorted(set(meta["public_prefixes"])))


def page_route_ws_origin_paths(app):
    return frozenset(_page_routes_meta(app)["ws_origin_paths"])


def page_route_cors_origins(app):
    return tuple(_page_routes_meta(app)["cors_origins"])


# --- agent capabilities ----------------------------------------------------

def get_agent_capabilities(gateway_id):
    """Capabilities of a gateway id from its instance and agent_capabilities hooks."""
    if not gateway_id or not isinstance(gateway_id, str):
        return frozenset()
    caps = set()
    try:
        from app.talk.gateway_manager import gateway_manager
        gateway = gateway_manager.get(gateway_id)
        if gateway is not None and getattr(gateway, "gateway_id", None) == gateway_id:
            for cap in getattr(gateway, "capabilities", ()) or ():
                if isinstance(cap, str) and cap:
                    caps.add(cap)
    except Exception as exc:
        logger.debug("Registered gateway capabilities unavailable for %s: %s", gateway_id, exc)
    for provider in _providers(AGENT_CAPABILITIES):
        if provider.get("gateway_id") == gateway_id:
            caps.update(provider.get("capabilities", ()))
    return frozenset(caps)


def agent_has_capability(gateway_id, capability):
    return bool(capability) and capability in get_agent_capabilities(gateway_id)


# --- admin actions ---------------------------------------------------------

def get_admin_actions():
    """All admin action providers (plain dicts with name, handler, ...)."""
    return list(_providers(ADMIN_ACTIONS))


def get_admin_action(name):
    """The first admin action provider with this name, or None."""
    if not name or not isinstance(name, str):
        return None
    for provider in _providers(ADMIN_ACTIONS):
        if provider.get("name") == name:
            return provider
    return None


# --- key destinations ------------------------------------------------------

def get_key_destinations():
    """All key destination providers (plain dicts with id, env_file, ...)."""
    return list(_providers(KEY_DESTINATIONS))


def get_key_destination(destination_id):
    """The first key destination provider with this id, or None."""
    if not destination_id or not isinstance(destination_id, str):
        return None
    for provider in _providers(KEY_DESTINATIONS):
        if provider.get("id") == destination_id:
            return provider
    return None


# --- health checks ---------------------------------------------------------

def get_health_checks(gateway_id=None):
    """Health check providers, all or only those for one gateway_id."""
    out = []
    for provider in _providers(HEALTH_CHECKS):
        if gateway_id is not None and provider.get("gateway_id") != gateway_id:
            continue
        out.append(provider)
    return out


# --- workspace folders -----------------------------------------------------

def get_workspace_folders():
    """Folders plugins own, in provider and preference order, duplicates once."""
    seen = set()
    out = []
    for provider in _providers(WORKSPACE_FOLDERS):
        for folder in provider.get("folders", ()):
            path = Path(folder)
            key = str(path)
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out
