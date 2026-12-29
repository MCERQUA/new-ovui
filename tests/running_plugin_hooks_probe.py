"""Start the whole app with a test page_routes provider and print what answers without sign-in.

Run in its own process by tests/test_plugin_hooks.py, because settings are read at import time.
The provider is registered before app.main is imported, so its routes are added during
create_app(), before app.main registers its blueprints. This is the order that matters for
page_routes ownership checks.

usage: python tests/running_plugin_hooks_probe.py <runtime-tmp-dir>
stdout: one line starting with PROBE; the rest is the app log.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _move_runtime(tmp):
    import app.files.paths as paths
    runtime = paths.RUNTIME_DIR
    for name, value in list(vars(paths).items()):
        if name.isupper() and isinstance(value, (str, Path)):
            path = Path(value)
            if path == runtime or runtime in path.parents:
                moved = tmp / path.relative_to(runtime)
                setattr(paths, name, str(moved) if isinstance(value, str) else moved)
    shutil.copytree(ROOT / "plugins", tmp / "plugins", ignore=shutil.ignore_patterns("__pycache__"))
    paths.PLUGIN_DIR = tmp / "plugins"
    for folder in ("uploads", "canvas-pages", "music", "generated_music", "faces", "profiles", "db"):
        (tmp / folder).mkdir(exist_ok=True)
    os.environ["BIZ_DB_DIR"] = str(tmp / "db")


def _register_test_provider():
    from flask import jsonify
    from app.plugins import hooks
    from app.plugins import plugins as registry

    def bind_prefix(app):
        app.add_url_rule(
            "/api/zz/ping",
            "zz_plugin_ping",
            lambda: jsonify({"ok": True, "provider": "zz-plugin"}),
        )

    registry.register_hook_provider(
        hooks.PAGE_ROUTES,
        {
            "id": "zz-pages",
            "bind": bind_prefix,
            "public_prefixes": ["/api/"],
        },
        key="zz-pages",
        plugin="zz-plugin",
    )

    def bind_collision(app):
        app.add_url_rule(
            "/api/plugins",
            "zz_plugin_collision",
            lambda: jsonify({"ok": True, "provider": "collide-plugin"}),
        )

    registry.register_hook_provider(
        hooks.PAGE_ROUTES,
        {
            "id": "collide-pages",
            "bind": bind_collision,
            "public_exact": ["/api/plugins"],
        },
        key="collide-pages",
        plugin="collide-plugin",
    )


def main(tmp):
    _move_runtime(tmp)
    _register_test_provider()
    import app.main as server

    app = server.app
    client = app.test_client(use_cookies=False)
    requests = [
        ("GET", "/api/zz/ping"),
        ("GET", "/api/zz/missing"),
        ("GET", "/api/plugins"),
        ("GET", "/api/commands"),
        ("GET", "/api/session"),
        ("GET", "/api/memory-status"),
        ("GET", "/api/services/catalog"),
        ("POST", "/api/workspace/mkdir"),
        ("GET", "/example-gateway/ping"),
    ]
    answers = []
    for method, path in requests:
        kwargs = {"json": {}} if method == "POST" else {}
        answer = client.open(path, method=method, **kwargs)
        answers.append({
            "method": method,
            "path": path,
            "status": answer.status_code,
            "body": answer.get_data(as_text=True)[:200],
        })
    print("PROBE" + json.dumps({
        "answers": answers,
        "hook_failures": app.extensions.get("plugin_hook_failures", {}),
        "rules": len(list(app.url_map.iter_rules())),
    }), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
    os._exit(0)  # the app starts background threads that are not ours to wait for
