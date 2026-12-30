#!/usr/bin/env python3
"""Start the app in a scratch folder for tests/test_plugin_off_on.py.

This file is the child process.  The test builds a temporary copy of only the
plugin folders it wants, writes a JSON spec, and runs this script with a clean
environment.  The script:

* points every runtime path at the scratch folder before app.main is imported;
* makes ``plugins`` resolve only to the scratch copy (never the repo plugins);
* blocks non-loopback sockets and records every attempt;
* records every thread, route, hook and log line;
* prints one line starting with ``RESULT`` and exits with os._exit (so daemon
  threads a plugin started cannot keep the child alive).
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import socket
import sys
import threading
import time
import traceback
from pathlib import Path


class RequestTimeout(Exception):
    pass


def _on_alarm(signum, frame):
    raise RequestTimeout("request exceeded probe time limit")


def _owner_from_path(path, plugin_root: Path, folder_to_id: dict):
    if not path:
        return None
    try:
        p = Path(str(path)).resolve()
    except Exception:
        p = Path(str(path))
    try:
        rel = p.relative_to(plugin_root.resolve())
    except Exception:
        return None
    if len(rel.parts) < 2:
        return None
    folder = rel.parts[0]
    return folder_to_id.get(folder)


def _callable_file(fn):
    fn = getattr(fn, "__func__", fn)
    code = getattr(fn, "__code__", None)
    if code is not None:
        return code.co_filename
    try:
        import inspect

        return inspect.getsourcefile(fn)
    except Exception:
        return None


def _callable_module(fn):
    return getattr(fn, "__module__", None)


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    root = Path(spec["root"]).resolve()
    tmp = Path(spec["tmp"]).resolve()
    plugin_root = tmp / "plugins"
    rt = tmp / "rt"
    for name in (
        "plugins", "rt", "canvas-pages", "uploads", "music", "generated_music",
        "faces", "profiles", "db", "workspace", "captures", "home", "code-workspace",
        "catalog", "runtime",
    ):
        if name == "plugins":
            plugin_root.mkdir(parents=True, exist_ok=True)
        elif name == "runtime":
            (tmp / "runtime").mkdir(parents=True, exist_ok=True)
        else:
            (tmp / name).mkdir(parents=True, exist_ok=True)
    if not (plugin_root / "__init__.py").is_file():
        (plugin_root / "__init__.py").write_text("")

    # Folder name -> manifest id, read before any app import touches things.
    folder_to_id = {}
    declared_manifests = {}
    for folder in sorted(plugin_root.iterdir()):
        if not folder.is_dir():
            continue
        mp = folder / "plugin.json"
        if not mp.is_file():
            continue
        try:
            manifest = json.loads(mp.read_text())
            folder_to_id[folder.name] = manifest.get("id", folder.name)
            declared_manifests[folder.name] = manifest
        except Exception:
            folder_to_id[folder.name] = folder.name
            declared_manifests[folder.name] = {}

    # ---- environment: every writable path inside tmp, no inherited keys ------
    for k in list(os.environ):
        if k.startswith(("OVUI_", "OVU_", "OPENCLAW", "CLAWDBOT", "POSTIZ", "SUNO",
                         "BIZ_", "HUB_", "PLATFORM_", "CLERK", "VITE_", "AGENT_",
                         "JAMBOT_", "TENANT_", "HOST_", "ALLOWED_", "UNLIMITED_",
                         "DATA_DIR", "RUNTIME_DIR", "WORKSPACE_DIR", "CAPTURES_DIR",
                         "JAMFLOW", "PROVIDER_", "PUSH_", "TRUSTED_", "PUBLIC_",
                         "VOICE_", "AUTH_", "CANVAS_", "UPLOADS_")):
            os.environ.pop(k, None)
    for k in list(os.environ):
        if k.endswith(("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD")):
            os.environ.pop(k, None)

    env = {
        "JAMBOT_TENANT": "probe",
        "TENANT_NAME": "probe",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(tmp / "home"),
        "PLUGIN_DIR": str(plugin_root),
        "BUNDLED_PLUGIN_DIR": str(plugin_root),
        "PLUGIN_CATALOG_DIR": str(tmp / "catalog"),
        "CANVAS_PAGES_DIR": str(tmp / "canvas-pages"),
        "OVUI_DB_PATH": str(tmp / "db" / "usage.db"),
        "WORKSPACE_DIR": str(tmp / "workspace"),
        "CODE_WORKSPACE_DIR": str(tmp / "code-workspace"),
        "CAPTURES_DIR": str(tmp / "captures"),
        "BIZ_DB_DIR": str(tmp / "db"),
        "RUNTIME_DIR": str(tmp / "runtime"),
        "JAMFLOW_RUNTIME_DIR": str(tmp / "runtime" / "jamflow"),
        "HUB_DIR": str(tmp / "hub"),
        "HOST_HOLDS_DIR": str(tmp / "host-holds"),
        "SUNO_COUNT_DIR": str(tmp / "suno-count"),
        "SUNO_ALARM_DIR": str(tmp / "suno-alarm"),
        "POSTIZ_OFF_DIR": str(tmp / "postiz-off"),
        "POSTIZ_AUDIT_LOG": str(tmp / "postiz-audit.log"),
        "POSTIZ_OWNER_MAP": str(tmp / "postiz-owner-map.json"),
        "POSTIZ_PROXY_OFF_PATH": str(tmp / "postiz-proxy-off"),
        "PROVIDER_RECEIPTS_DIR": str(tmp / "provider-receipts"),
        "DATA_DIR": str(tmp / "data"),
    }
    os.environ.update(env)

    # Make ``plugins`` resolve to tmp/plugins only, and never to the repo copy.
    root_str = str(root)
    tmp_str = str(tmp)
    sys.path[:] = [tmp_str, root_str] + [
        p for p in sys.path if p not in ("", ".", root_str, tmp_str)
    ]

    # No .env from the repo may overwrite the scratch environment.
    import dotenv

    dotenv.load_dotenv = lambda *a, **k: False

    # ---- record logs from the very beginning ---------------------------------
    logs = []

    class _LogHandler(logging.Handler):
        def emit(self, record):
            try:
                msg = record.getMessage()
                tb = ""
                if record.exc_info:
                    tb = "".join(traceback.format_exception(*record.exc_info))
                logs.append({
                    "level": record.levelname,
                    "name": record.name,
                    "message": msg,
                    "traceback": tb[:8000],
                })
            except Exception:
                pass

    logging.getLogger().addHandler(_LogHandler())
    logging.getLogger().setLevel(logging.INFO)

    # ---- record threads -------------------------------------------------------
    started_threads = []
    _real_thread_start = threading.Thread.start

    def _thread_info(t):
        target = getattr(t, "_target", None)
        fn = getattr(target, "__func__", target) if target is not None else None
        if fn is None:
            run = type(t).run
            fn = getattr(run, "__func__", run)
        module = _callable_module(fn) if fn is not None else None
        qual = getattr(fn, "__qualname__", None) if fn is not None else None
        file = _callable_file(fn) if fn is not None else None
        owner = _owner_from_path(file, plugin_root, folder_to_id)
        if owner is None and module and module.startswith("plugins."):
            owner = module.split(".", 2)[1]
        if owner is None and module and module.startswith("plugin_"):
            parts = module.split("_")
            if len(parts) >= 2:
                candidate = parts[1]
                if candidate in folder_to_id.values():
                    owner = candidate
        return {
            "name": t.name,
            "daemon": bool(getattr(t, "daemon", False)),
            "alive": bool(t.is_alive()) if t is not threading.current_thread() else True,
            "module": module,
            "function": qual,
            "file": file,
            "owner": owner,
        }

    def _track_start(self):
        info = _thread_info(self)
        info["at"] = round(time.time(), 3)
        started_threads.append(info)
        return _real_thread_start(self)

    threading.Thread.start = _track_start

    # ---- block and record non-loopback network -------------------------------
    network_attempts = []
    _real_connect = socket.socket.connect
    _real_connect_ex = socket.socket.connect_ex
    _real_getaddrinfo = socket.getaddrinfo

    def _is_loopback(host):
        h = str(host)
        if h.startswith("[") and h.endswith("]"):
            h = h[1:-1]
        return (
            h in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "::", "")
            or h.startswith("127.")
        )

    def _guard_connect(self, address):
        if self.family != socket.AF_UNIX and isinstance(address, tuple):
            host = address[0]
            if not _is_loopback(host):
                network_attempts.append(f"connect:{host}:{address[1]}")
                raise OSError(101, f"network is blocked in tests: {host}")
        return _real_connect(self, address)

    def _guard_connect_ex(self, address):
        if self.family != socket.AF_UNIX and isinstance(address, tuple):
            host = address[0]
            if not _is_loopback(host):
                network_attempts.append(f"connect_ex:{host}:{address[1]}")
                return 101
        return _real_connect_ex(self, address)

    def _guard_getaddrinfo(host, port, *a, **k):
        if host is None:
            return _real_getaddrinfo(host, port, *a, **k)
        h = host.decode() if isinstance(host, bytes) else str(host)
        if not _is_loopback(h):
            network_attempts.append(f"dns:{h}")
            raise socket.gaierror(socket.EAI_NONAME, f"network is blocked in tests: {h}")
        return _real_getaddrinfo(host, port, *a, **k)

    socket.socket.connect = _guard_connect
    socket.socket.connect_ex = _guard_connect_ex
    socket.getaddrinfo = _guard_getaddrinfo

    # ---- point app.files.paths runtime constants at the scratch runtime ------
    import app.files.paths as paths

    old_rt = str(paths.RUNTIME_DIR)
    for name, value in list(vars(paths).items()):
        if name.isupper() and isinstance(value, (str, Path)):
            s = str(value)
            if s.startswith(old_rt + os.sep) or s == old_rt:
                tail = s[len(old_rt):].lstrip(os.sep)
                moved = rt / tail if tail else rt
                setattr(paths, name, str(moved) if isinstance(value, str) else moved)

    # ---- start the app like app.main's entry point does ----------------------
    t0 = time.time()
    import app.main as server

    app = server.app
    for limiter in app.extensions.get("limiter", ()):
        try:
            limiter.enabled = False
        except Exception:
            pass

    import app.plugins.plugins as plugin_mod

    startup_hook_errors = []
    try:
        plugin_mod.run_startup_hooks()
    except Exception as exc:
        startup_hook_errors.append(f"{type(exc).__name__}: {exc}")
    try:
        services = getattr(server, "_services", None)
        if services is not None:
            set_job_listener = services.get("music.suno.set_job_listener")
            start_collector = services.get("music.suno.start_collector")
            if set_job_listener:
                set_job_listener(getattr(server, "push_song_job", None))
            if start_collector:
                start_collector()
    except Exception as exc:
        startup_hook_errors.append(f"services: {type(exc).__name__}: {exc}")
    start_s = round(time.time() - t0, 3)

    client = app.test_client(use_cookies=False)

    # ---- helpers for ownership and snapshots ---------------------------------
    def fn_owner(fn):
        fn = getattr(fn, "__func__", fn)
        file = _callable_file(fn)
        owner = _owner_from_path(file, plugin_root, folder_to_id)
        if owner:
            return owner
        module = _callable_module(fn) or ""
        if module.startswith("plugins."):
            return module.split(".", 2)[1]
        return None

    def provider_owner(name, provider, hook_name=None):
        if hook_name is not None:
            try:
                tracked = plugin_mod.hook_provider_owner(hook_name, provider)
            except Exception:
                tracked = None
            if tracked:
                return tracked
        if isinstance(provider, dict):
            for key in ("handler", "bind", "check", "hint", "read", "write", "installed"):
                val = provider.get(key)
                if callable(val):
                    o = fn_owner(val)
                    if o:
                        return o
            if provider.get("gateway_id") in folder_to_id.values():
                return provider.get("gateway_id")
            if provider.get("id") in folder_to_id.values():
                return provider.get("id")
            return None
        return fn_owner(provider)

    def rate_limits_now():
        """Return every limit registered on a view, in registration order."""
        limiter = getattr(app, "limiter", None)
        if limiter is None:
            ext = app.extensions.get("limiter")
            if isinstance(ext, (list, tuple)):
                ext = ext[0] if ext else None
            limiter = ext
        manager = getattr(limiter, "limit_manager", None)
        if manager is None:
            return {"error": "no limiter"}
        out = {}
        try:
            decorated = getattr(manager, "_decorated_limits", {}) or {}
            for name, group in decorated.items():
                entries = []
                for item in list(group):
                    runtime = getattr(item, "limit", item)
                    limit_obj = getattr(runtime, "limit", None)
                    entries.append({
                        "limit": str(limit_obj if limit_obj is not None else runtime),
                        "override_defaults": bool(getattr(runtime, "override_defaults", False)),
                        "exempt": getattr(runtime, "exempt_when", None) is not None,
                    })
                out[str(name)] = entries
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}
        return out

    def take_snapshot():
        hooks = {}
        try:
            legacy = {}
            legacy_order = []
            for hname, provider in list(plugin_mod._hooks.items()):
                o = provider_owner(hname, provider)
                legacy_order.append({"name": hname, "owner": o})
                if o:
                    legacy[hname] = o
            providers = {}
            providers_order = {}
            for hname, bucket in list(plugin_mod._hook_providers.items()):
                entries = []
                keys = plugin_mod._hook_provider_keys.get(hname, {}) if hasattr(
                    plugin_mod, "_hook_provider_keys"
                ) else {}
                key_by_provider = {id(v): k for k, v in keys.items()}
                for p in bucket:
                    entries.append({
                        "key": key_by_provider.get(id(p)),
                        "owner": provider_owner(hname, p, hook_name=hname),
                    })
                providers[hname] = entries
                providers_order[hname] = [
                    {"key": e["key"], "owner": e["owner"]} for e in entries
                ]
            startup = {}
            startup_order = []
            for hname, fn in list(plugin_mod._startup_hooks.items()):
                o = fn_owner(fn)
                startup[hname] = o
                startup_order.append({"name": hname, "owner": o})
            hooks = {
                "legacy": legacy,
                "legacy_order": legacy_order,
                "providers": providers,
                "providers_order": providers_order,
                "startup": startup,
                "startup_order": startup_order,
            }
        except Exception as exc:
            hooks = {"snapshot_error": f"{type(exc).__name__}: {exc}"}
        alive = [_thread_info(t) for t in threading.enumerate()]
        return {
            "loaded": sorted(plugin_mod.get_loaded_plugin_ids()),
            "hooks": hooks,
            "rate_limits": rate_limits_now(),
            "alive_threads": alive,
            "plugin_threads_alive": [t for t in alive if t.get("owner")],
        }

    def rules_now():
        items = []
        for rule in app.url_map.iter_rules():
            methods = sorted((rule.methods or set()) - {"HEAD", "OPTIONS"})
            if not methods:
                continue
            view = app.view_functions.get(rule.endpoint)
            owner = fn_owner(view) if view is not None else None
            if owner is None:
                owned_eps = app.extensions.get("_plugin_endpoint_rules") or {}
                for candidate_owner, by_endpoint in owned_eps.items():
                    if rule.endpoint in (by_endpoint or {}):
                        owner = candidate_owner
                        break
            if owner is None:
                m = re.match(r"^/plugins/([^/]+)/", rule.rule)
                if m and (m.group(1) in folder_to_id.values() or m.group(1) in folder_to_id):
                    owner = folder_to_id.get(m.group(1), m.group(1))
            items.append({
                "rule": rule.rule,
                "endpoint": rule.endpoint,
                "methods": methods,
                "owner": owner,
            })
        return sorted(items, key=lambda x: (x["rule"], x["endpoint"], ",".join(x["methods"])))

    def do_request(spec_req):
        method = str(spec_req.get("method", "GET")).upper()
        path = spec_req["path"]
        kwargs = {}
        if "json" in spec_req:
            kwargs["json"] = spec_req["json"]
        elif method not in ("GET", "HEAD") and spec_req.get("send_json", True):
            kwargs["json"] = {}
        if spec_req.get("headers"):
            kwargs["headers"] = spec_req["headers"]
        timeout = float(spec_req.get("timeout", 10))
        body_limit = int(spec_req.get("body_limit", 300000))
        signal.signal(signal.SIGALRM, _on_alarm)
        signal.setitimer(signal.ITIMER_REAL, timeout)
        try:
            resp = client.open(path, method=method, **kwargs)
            try:
                raw = resp.get_data()
            finally:
                resp.close()
            result = {
                "status": resp.status_code,
                "content_type": resp.content_type,
                "length": len(raw),
            }
            text = raw.decode("utf-8", "replace")
            if len(text) > body_limit:
                result["body"] = text[:body_limit]
                result["truncated"] = True
            else:
                result["body"] = text
            ctype = (resp.content_type or "").lower()
            if "json" in ctype or text.lstrip().startswith(("{", "[")):
                try:
                    result["json"] = json.loads(text)
                except Exception:
                    pass
            return result
        except Exception as exc:
            return {
                "error": f"{type(exc).__name__}: {exc}",
                "timed_out": isinstance(exc, RequestTimeout),
            }
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

    def fill_rule(rule: str) -> str:
        def repl(m):
            kind = (m.group(1) or "").split("(")[0].strip()
            if kind == "any":
                options = m.group(1)[4:].split(",")
                return options[0].strip(" '\")")
            if kind in ("int", "integer"):
                return "1"
            if kind == "float":
                return "1.0"
            if kind == "uuid":
                return "00000000-0000-0000-0000-000000000000"
            if kind == "path":
                return "x"
            return "x"

        return re.sub(r"<(?:([^<>:]+(?:\([^)]*\))?):)?[^<>]+>", repl, rule)

    def run_steps():
        results = {}
        ordered = []
        for i, step in enumerate(spec.get("steps", [])):
            kind = step.get("kind", "request")
            label = step.get("label") or f"step-{i}"
            if kind == "request":
                res = do_request(step)
            elif kind == "snapshot":
                res = take_snapshot()
            elif kind == "rules":
                res = rules_now()
            elif kind == "wait":
                time.sleep(float(step.get("seconds", 0.2)))
                res = {"waited": True}
            elif kind == "file_exists":
                res = {"exists": Path(step["path"]).exists()}
            else:
                res = {"error": f"unknown step kind {kind}"}
            results[label] = res
            ordered.append({"label": label, "kind": kind, "result": res})
        return results, ordered

    # ---- optional automatic route probes for plugin-owned routes -------------
    def probe_plugin_routes():
        answers = {}
        for rule in rules_now():
            if not rule["owner"]:
                continue
            path = fill_rule(rule["rule"])
            for method in rule["methods"]:
                if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    continue
                req_path = path
                if method == "GET" and req_path.rstrip("/").endswith("/events"):
                    req_path += ("&" if "?" in req_path else "?") + "once=1"
                res = do_request({
                    "path": req_path, "method": method,
                    "body_limit": 2000, "timeout": 8,
                })
                answers[f"{method} {path}"] = res
        return answers

    # collect plugin metadata after load
    loaded_ids = sorted(plugin_mod.get_loaded_plugin_ids())
    plugins_meta = {}
    for pid in loaded_ids:
        manifest = plugin_mod.get_plugin(pid) or {}
        pdir = Path(manifest.get("_path", plugin_root / pid))
        page_files = []
        for entry in manifest.get("pages", []) or []:
            rel = entry.get("file")
            if rel:
                src = pdir / rel
                dst = Path(paths.CANVAS_PAGES_DIR) / Path(rel).name
                page_files.append({
                    "file": rel,
                    "basename": Path(rel).name,
                    "exists": src.is_file(),
                    "copied": dst.is_file(),
                })
        route_files = []
        for entry in manifest.get("routes", []) or []:
            mod = entry.get("module")
            if mod and mod.endswith(".py"):
                route_files.append({"module": mod, "exists": (pdir / mod).is_file()})
        plugins_meta[pid] = {
            "id": pid,
            "folder": pdir.name,
            "path": str(pdir),
            "pages": manifest.get("pages") or [],
            "page_files": page_files,
            "default_pages": manifest.get("default_pages") or [],
            "route_files": route_files,
            "requires_plugins": manifest.get("requires_plugins"),
            "provides": manifest.get("provides"),
            "app_hooks": manifest.get("app_hooks"),
        }

    all_plugins = dict(folder_to_id)
    plugin_dirs = set(folder_to_id.keys())

    auto_routes = {}
    if spec.get("probe_plugin_routes"):
        auto_routes = probe_plugin_routes()

    step_results, ordered_steps = run_steps()

    # snapshot after everything as a final safety record
    final_snapshot = take_snapshot()
    alive_threads = final_snapshot["alive_threads"]

    result = {
        "start_s": start_s,
        "all_plugins": all_plugins,
        "declared": declared_manifests,
        "loaded": loaded_ids,
        "plugins": plugins_meta,
        "rules": rules_now(),
        "route_answers": auto_routes,
        "steps": step_results,
        "ordered_steps": ordered_steps,
        "snapshot": final_snapshot,
        "startup_hook_errors": startup_hook_errors,
        "hook_failures": {
            str(k): str(v) for k, v in (app.extensions.get("plugin_hook_failures") or {}).items()
        },
        "app_hooks_failed": {
            str(k): str(v) for k, v in (app.extensions.get("plugin_app_hooks_failed") or {}).items()
        },
        "threads_started": started_threads,
        "alive_threads": alive_threads,
        "plugin_threads_started": [t for t in started_threads if t.get("owner")],
        "plugin_threads_alive": [t for t in alive_threads if t.get("owner")],
        "network_attempts": network_attempts,
        "logs": logs[:5000],
        "log_count": len(logs),
    }
    sys.stdout.write("RESULT" + json.dumps(result) + "\n")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.stdout.write("PROBE_ERROR" + traceback.format_exc() + "\n")
        sys.stdout.flush()
        os._exit(1)
