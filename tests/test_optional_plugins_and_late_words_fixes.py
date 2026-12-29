"""Tests for 8 optional plugins registered via plugin.json + late-words fixes.

Covers:
1. Core (server.py and app/talk/conversation.py) never imports any of the 8 optional plugins directly:
   maps, stories, teleprompter, capture, chatgpt-import, three-d, terminal, browser.
2. With plugins present: load_plugins(app, sock=sock, include_bundled=True) registers all 8
   (including /ws/terminal and /ws/browse-stream sockets and the browse_state hook),
   their routes answer (not 404), and their pages appear in canvas-pages / manifest menu.
3. Without those 8 plugins: app starts cleanly, every one of their routes answers 404,
   seed_default_pages skips their 7 pages, and /api/canvas/manifest hides them from the menu.
4. Late words (no browser open): zero 4x/sec polling — push loop takes once, requeues, and
   blocks on proactive_push.wait_for_browser_connect() until a browser connects.
5. Late words (error with no text): detached error turn is delivered to screen as a silent
   `turn_error` frame (no TTS, no raw error leak) instead of only logging and dropping.
"""
from __future__ import annotations

import ast
import http.server
import importlib.util
import json
import socketserver
import threading
import time
from pathlib import Path

from flask import Flask
from flask_sock import Sock

ROOT = Path(__file__).resolve().parents[1]
EIGHT_PLUGINS = (
    "maps",
    "stories",
    "teleprompter",
    "capture",
    "chatgpt-import",
    "three-d",
    "terminal",
    "browser",
)
SEVEN_PLUGIN_PAGES = (
    "interactive-map.html",
    "camera-capture.html",
    "site-capture.html",
    "job-albums.html",
    "chatgpt-import.html",
    "browse-viewer.html",
    "terminal.html",
)
FORBIDDEN_CORE_IMPORTS = {
    "plugins.maps.maps",
    "plugins.maps.geo",
    "plugins.stories.story",
    "plugins.teleprompter.teleprompter",
    "plugins.capture.capture",
    "plugins.chatgpt-import.chatgpt_import",
    "plugins.three-d.meshy",
    "plugins.browser.browse",
    "plugins.terminal.terminal_sandbox",
}


def _load_tmux_gateway_class():
    mod_path = ROOT / 'plugins' / 'tmux-agent' / 'gateway.py'
    spec = importlib.util.spec_from_file_location("test_tmux_agent_gw_step2", str(mod_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.TmuxAgentGateway


def test_core_has_zero_direct_imports_of_the_eight_plugins():
    violations = []
    for path in (ROOT / 'app' / 'main.py', ROOT / 'app' / 'factory.py', ROOT / 'app' / 'talk' / 'conversation.py', ROOT / 'app' / 'pages' / 'canvas.py'):
        rel = path.name
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in FORBIDDEN_CORE_IMPORTS:
                        violations.append(f"{rel}:{node.lineno} import {a.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module in FORBIDDEN_CORE_IMPORTS:
                    violations.append(f"{rel}:{node.lineno} from {node.module}")
                for a in node.names:
                    full = f"{node.module}.{a.name}"
                    if full in FORBIDDEN_CORE_IMPORTS:
                        violations.append(f"{rel}:{node.lineno} from {node.module} import {a.name}")
    assert violations == [], f"Core still imports optional plugins directly: {sorted(violations)}"


def test_all_eight_plugins_have_valid_manifests_and_load_via_loader(tmp_path, monkeypatch):
    import app.plugins.plugins as pl

    for pid in EIGHT_PLUGINS:
        manifest_path = ROOT / "plugins" / pid / "plugin.json"
        assert manifest_path.is_file(), f"missing {manifest_path}"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert data["id"] == pid

    app = Flask("test-with-8-plugins")
    sock = Sock(app)
    monkeypatch.setattr(pl, "_registry", {})
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "_plugins_loaded_roots", None)
    monkeypatch.setattr(pl, "_loaded_registry_id", None)
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", ROOT / "plugins")
    monkeypatch.setattr(pl, "PLUGIN_DIR", tmp_path / "empty-user-plugins")

    pl.load_app_hooks(app)
    pl.load_plugins(app, sock=sock, include_bundled=True)

    for pid in EIGHT_PLUGINS:
        assert pl.is_plugin_active(pid), f"{pid} should be active"

    assert pl.get_hook("browse_state") is not None
    assert app.extensions.get("plugin_app_hooks_failed") == {}

    rules = {r.rule for r in app.url_map.iter_rules()}
    assert "/api/maps/config" in rules
    assert "/api/geo/census" in rules
    assert any(r.startswith("/api/story") for r in rules)
    assert any(r.startswith("/api/teleprompter") for r in rules)
    assert any(r.startswith("/api/capture") for r in rules)
    assert any(r.startswith("/api/import/chatgpt") for r in rules)
    assert any(r.startswith("/api/meshy") for r in rules)
    assert any(r.startswith("/api/browse") for r in rules)
    assert "/ws/browse-stream" in rules
    assert "/ws/terminal" in rules


def test_install_without_eight_plugins_starts_returns_404_and_hides_from_menu(tmp_path, monkeypatch):
    import app.pages.canvas as canvas_mod
    import app.pages.default_pages as dp
    import app.plugins.plugins as pl

    empty_bundled = tmp_path / "empty-bundled"
    empty_user = tmp_path / "empty-user"
    empty_bundled.mkdir()
    empty_user.mkdir()

    monkeypatch.setattr(pl, "_registry", {})
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "_plugins_loaded_roots", None)
    monkeypatch.setattr(pl, "_loaded_registry_id", None)
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", empty_bundled)
    monkeypatch.setattr(pl, "PLUGIN_DIR", empty_user)

    app = Flask("test-without-8-plugins")
    app.config["TESTING"] = True
    sock = Sock(app)
    app.register_blueprint(canvas_mod.canvas_bp)
    pl.load_app_hooks(app)
    pl.load_plugins(app, sock=sock, include_bundled=True)

    for pid in EIGHT_PLUGINS:
        assert not pl.is_plugin_active(pid), f"{pid} must not be active without plugins/"
    assert pl.get_hook("browse_state") is None

    client = app.test_client()
    for path in (
        "/api/maps/config",
        "/api/geo/census",
        "/api/story/status",
        "/api/teleprompter/scripts",
        "/api/capture/albums",
        "/api/import/chatgpt/status",
        "/api/meshy/status",
        "/api/browse/status",
        "/ws/browse-stream",
        "/ws/terminal",
    ):
        resp = client.get(path)
        assert resp.status_code == 404, f"{path} returned {resp.status_code}, expected 404"

    # seed_default_pages must NOT place any of the 7 plugin pages, while keeping core desktop.html
    pages_dir = tmp_path / "canvas-pages"
    kept_path = tmp_path / "kept.json"
    dp.seed_default_pages(ROOT / 'web' / 'start', pages_dir, kept_path)
    seeded = {p.name for p in pages_dir.iterdir() if p.is_file()}
    assert "desktop.html" in seeded
    for pg in SEVEN_PLUGIN_PAGES:
        assert pg not in seeded, f"{pg} should not be seeded when its plugin is absent"

    # Even if a stale copy exists in the manifest, /api/canvas/manifest (the menu) must NOT show it
    fake_manifest = {
        "pages": {
            "desktop": {"filename": "desktop.html", "title": "Desktop"},
            **{pg.removesuffix(".html"): {"filename": pg, "title": pg} for pg in SEVEN_PLUGIN_PAGES},
        },
        "categories": {},
        "last_updated": "2026-12-28T00:00:00Z",
    }
    monkeypatch.setattr(canvas_mod, "_private_canvas_api_denied", lambda *_a, **_kw: None)
    monkeypatch.setattr(canvas_mod, "sync_canvas_manifest", lambda: fake_manifest)
    monkeypatch.setattr(canvas_mod, "load_canvas_manifest", lambda: fake_manifest)

    resp = client.get("/api/canvas/manifest?sync=1")
    assert resp.status_code == 200
    menu_pages = set(resp.get_json()["pages"].keys())
    assert "desktop" in menu_pages
    for pg in SEVEN_PLUGIN_PAGES:
        assert pg.removesuffix(".html") not in menu_pages, f"menu still shows {pg} without plugin"



def test_an_app_without_add_ons_starts_with_its_own_pages_only(tmp_path, monkeypatch):
    """Every page in an add-on's folder waits for its add-on, also one that is added tomorrow."""
    import json

    import app.pages.default_pages as dp
    from app.plugins import plugins

    start = ROOT / 'web' / 'start'
    in_add_ons = {p.name: p.parent.parent.name for p in dp.ready_made_pages(start).values() if p.parent != start}
    assert len(in_add_ons) > 7 and dp.load_page_owners(start) == in_add_ons

    monkeypatch.setattr(plugins, 'is_plugin_active', lambda plugin_id: False)
    monkeypatch.setenv('EXTRA_PAGES', 'dj-booth,post-feed')
    dp.seed_default_pages(start, tmp_path / 'none', tmp_path / 'kept.json')
    placed = {p.name for p in (tmp_path / 'none').iterdir()}
    assert placed == {p.name for p in start.iterdir() if p.is_file() and not p.name.startswith('.')}

    monkeypatch.setattr(plugins, 'is_plugin_active', lambda plugin_id: plugin_id == 'images')
    dp.seed_default_pages(start, tmp_path / 'one', tmp_path / 'kept2.json')
    more = {p.name for p in (tmp_path / 'one').iterdir()} - placed
    assert more == {name for name, owner in in_add_ons.items() if owner == 'images'} and len(more) == 5

    assert dp.load_page_owners(tmp_path) == {}
    (tmp_path / dp.SHIPPED_LIST).write_text(json.dumps({'owners': ['odd'], 'pages': {}}))
    assert dp.load_page_owners(tmp_path) == {}


class _MockBridgeServer:
    """Minimal HTTP bridge server recording /push and /push-ack calls."""

    def __init__(self, initial_items: list[dict]):
        self.lock = threading.Lock()
        self.queue: list[dict] = list(initial_items)
        self.in_flight: dict[str, dict] = {}
        self.push_calls = 0
        self.acks: list[dict] = []
        self._cond = threading.Condition(self.lock)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/push"):
                    with outer._cond:
                        outer.push_calls += 1
                        if not outer.queue:
                            outer._cond.wait(timeout=0.3)
                        item = outer.queue.pop(0) if outer.queue else None
                        if item:
                            outer.in_flight[item["id"]] = item
                    body = json.dumps({"item": item}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b"{}"
                data = json.loads(raw.decode() or "{}")
                if self.path == "/push-ack":
                    with outer._cond:
                        outer.acks.append(data)
                        item = outer.in_flight.pop(data.get("id", ""), None)
                        if item and not data.get("delivered"):
                            outer.queue.insert(0, item)
                            outer._cond.notify_all()
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

        class _ReuseTCP(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._srv = _ReuseTCP(("127.0.0.1", 0), Handler)
        self.port = self._srv.server_address[1]
        self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        with self._cond:
            self._cond.notify_all()
        self._srv.shutdown()
        self._srv.server_close()


def test_late_words_waits_for_browser_connect_with_zero_polling(monkeypatch):
    import app.talk.proactive_push as pp

    bridge = _MockBridgeServer([{"id": "item-1", "text": "hello late", "session": "s1", "turn": "t1"}])
    Gw = _load_tmux_gateway_class()
    gw = Gw(
        bridge_url=f"http://127.0.0.1:{bridge.port}",
        token="tok",
        push_wait_s=0.25,
        auto_push=False,
    )

    browser_open = threading.Event()
    delivered_texts: list[tuple[str, str | None, str | None]] = []

    def fake_sink(text, session_key=None, run_id=None):
        if not browser_open.is_set():
            return 0
        delivered_texts.append((text, session_key, run_id))
        return 1

    old_sink = pp.get_proactive_sink()
    try:
        pp.register_proactive_sink(fake_sink)
        gw.set_push_handler(gw._app_push_handler)

        # Let the loop pick up the item once, fail delivery (0 browsers), requeue, and sleep on the event.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not bridge.acks:
            time.sleep(0.02)
        assert bridge.acks and bridge.acks[0] == {"id": "item-1", "delivered": False}

        # Wait 1.0s with NO browser open: must NOT poll 4x/sec!
        calls_after_first_nack = bridge.push_calls
        acks_after_first_nack = len(bridge.acks)
        time.sleep(1.0)
        assert bridge.push_calls == calls_after_first_nack, (
            f"push loop polled bridge while no browser was open ({calls_after_first_nack} -> {bridge.push_calls})"
        )
        assert len(bridge.acks) == acks_after_first_nack

        # Now a browser connects -> notify_browser_connected() wakes the loop immediately.
        browser_open.set()
        pp.notify_browser_connected()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not delivered_texts:
            time.sleep(0.02)

        assert delivered_texts == [("hello late", "s1", "t1")]
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not any(a.get("delivered") is True for a in bridge.acks):
            time.sleep(0.02)
        assert any(a == {"id": "item-1", "delivered": True} for a in bridge.acks)
    finally:
        gw.shutdown()
        pp.register_proactive_sink(old_sink)
        bridge.close()


def test_detached_turn_error_with_no_text_is_pushed_to_screen(monkeypatch):
    import app.talk.proactive_push as pp

    bridge = _MockBridgeServer([{"id": "err-1", "text": "", "error": "cli exited 1", "session": "s2", "turn": "t9"}])
    Gw = _load_tmux_gateway_class()
    gw = Gw(
        bridge_url=f"http://127.0.0.1:{bridge.port}",
        token="tok",
        push_wait_s=0.25,
        auto_push=False,
    )

    browser_open = threading.Event()
    received_errors: list[tuple[str, str | None, str | None]] = []

    def fake_error_sink(err, session_key=None, run_id=None):
        if not browser_open.is_set():
            return 0
        received_errors.append((err, session_key, run_id))
        return 1

    old_sink = pp.get_proactive_sink()
    old_err_sink = pp.get_proactive_error_sink()
    try:
        pp.register_proactive_sink(lambda *_a, **_kw: 0)
        pp.register_proactive_error_sink(fake_error_sink)
        gw.set_push_handler(gw._app_push_handler)

        # With 0 browsers, error turn is NOT dropped — it requeues and waits (zero polling).
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not bridge.acks:
            time.sleep(0.02)
        assert bridge.acks[0] == {"id": "err-1", "delivered": False}
        assert received_errors == []

        # Browser opens -> error is delivered to screen and acked delivered=True.
        browser_open.set()
        pp.notify_browser_connected()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not received_errors:
            time.sleep(0.02)
        assert received_errors == [("cli exited 1", "s2", "t9")]
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not any(a.get("delivered") is True for a in bridge.acks):
            time.sleep(0.02)
        assert any(a == {"id": "err-1", "delivered": True} for a in bridge.acks)
    finally:
        gw.shutdown()
        pp.register_proactive_sink(old_sink)
        pp.register_proactive_error_sink(old_err_sink)
        bridge.close()


def test_server_push_proactive_error_emits_silent_neutral_frame(tmp_path):
    """server.py's push_proactive_error sends a neutral turn_error frame with no audio and no raw error detail."""
    from tests.test_push_socket import FakeBrowserSocket, _load, _serve, _wait_until

    # Lift push_proactive_error alongside the existing push helpers.
    ns = _load(tmp_path / ".proactive-push.jsonl")
    tree = ast.parse((ROOT / 'app' / 'main.py').read_text(encoding="utf-8"))
    fn_nodes = [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "push_proactive_error"
    ]
    assert len(fn_nodes) == 1, "server.py must define push_proactive_error"
    exec(compile(ast.Module(body=fn_nodes, type_ignores=[]), str(ROOT / 'app' / 'main.py'), "exec"), ns)

    ws = FakeBrowserSocket()
    t = _serve(ns, ws)
    try:
        ws.browser_send({"type": "visibility", "visible": True})
        assert _wait_until(lambda: ns["_push_client_visible"].get(ws) is not None)

        seen = ns["push_proactive_error"]("internal traceback: secret detail", session_key="s2", run_id="t9")
        assert seen == 1
        frame = ws.wait_for(lambda f: f.get("type") == "turn_error")[0]
        assert frame["code"] == "turn_failed"
        assert frame["sessionKey"] == "s2"
        assert frame["runId"] == "t9"
        assert "audio" not in frame
        assert "secret detail" not in json.dumps(frame)
    finally:
        ws.browser_close()
        t.join(3)


def test_frontend_routes_and_displays_turn_error_without_tts():
    server_src = (ROOT / 'app' / 'main.py').read_text(encoding="utf-8")
    assert "from app.talk.proactive_push import register_proactive_sink" in server_src
    assert "register_proactive_sink(push_proactive_message)" in server_src
    push_js = (ROOT / 'web' / 'core' / 'pushChannel.js').read_text(encoding="utf-8")
    assert "'turn_error'" in push_js
    app_js = (ROOT / 'web' / 'main.js').read_text(encoding="utf-8")
    assert "case 'turn_error':" in app_js
    assert "addSystemMessage('The previous turn failed before finishing.')" in app_js
