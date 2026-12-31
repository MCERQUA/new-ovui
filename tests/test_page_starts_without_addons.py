"""The app page starts with any set of add-ons.

web/main.js imported four files of the music add-on by plain `import`. An add-on that is off, missing, or (as every
one without a face was) not served answers 404, and one 404 in the import tree stops the whole module: a blank page."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
IMPORT = re.compile(r"""^\s*(?:import|export)\b[^;'"]*?(?:from\s*)?['"]([^'"]+)['"]""", re.M)


def import_tree(start: Path) -> set:
    seen, todo = set(), [start]
    while todo:
        file = todo.pop()
        if file in seen:
            continue
        seen.add(file)
        if not file.is_file():
            continue
        for name in IMPORT.findall(file.read_text(errors="replace")):
            if name.startswith((".", "/")):
                name = name.split("?")[0]
                todo.append((ROOT / name.lstrip("/") if name.startswith("/") else file.parent / name).resolve())
    return seen


def test_no_plain_import_of_an_addon_in_the_app_page():
    tree = import_tree(ROOT / "web" / "main.js")
    assert len(tree) > 10
    assert [str(f) for f in tree if (ROOT / "plugins") in f.parents] == []
    assert [str(f) for f in tree if not f.is_file()] == []


def test_the_check_sees_a_plain_import(tmp_path):
    (tmp_path / "main.js").write_text("import { a } from './gone.js';\n")
    assert tmp_path / "gone.js" in import_tree(tmp_path / "main.js")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import app.pages.canvas as canvas
    import app.people.auth as auth
    import app.plugins.plugins as plugins
    folder = tmp_path / "plugins" / "no-face"
    (folder / "web" / "deep").mkdir(parents=True)
    (folder / "routes").mkdir()
    (folder / "plugin.json").write_text(json.dumps({"id": "no-face", "name": "No face"}))
    (folder / "web" / "a.js").write_text("export const a = 1;")
    (folder / "web" / "deep" / "b.css").write_text("b{}")
    (folder / "web" / "notes.json").write_text('{"k": "private-json"}')
    (folder / "routes" / "a.py").write_text("# private-source")
    music = tmp_path / "plugins" / "music"
    (music / "web").mkdir(parents=True)
    (music / "web" / "a.js").write_text("export const m = 1;")
    (music / "plugin.json").write_text(json.dumps({"id": "music", "name": "Music"}))
    plain = tmp_path / "plugins" / "plain"
    plain.mkdir()
    (plain / "plugin.json").write_text(json.dumps({"id": "plain", "name": "Plain"}))
    offers = tmp_path / "plugins" / "offers"
    offers.mkdir()
    (offers / "plugin.json").write_text(json.dumps({"id": "offers", "name": "Offers", "page_features": ["ptt-hotkey", 7]}))
    monkeypatch.setattr(plugins, "PLUGIN_DIR", tmp_path / "plugins")
    monkeypatch.setattr(plugins, "_registry", {})
    monkeypatch.setattr(plugins, "_disabled_plugins", set())
    monkeypatch.setattr(plugins, "_disabled_saved", {})
    monkeypatch.setattr(canvas, "CANVAS_REQUIRE_AUTH", True)
    monkeypatch.delenv("AGENT_API_KEY", raising=False)
    monkeypatch.setattr(auth, "get_token_from_request", lambda: None)
    from app.factory import create_app
    app, _ = create_app(config_override={"TESTING": True})
    from app.plugins.plugins_routes import plugins_bp
    if "plugins" not in app.blueprints:
        app.register_blueprint(plugins_bp)
    plugins.load_plugins(app)
    return app.test_client()


@pytest.mark.parametrize("rel", ["web/a.js", "web/deep/b.css"])
def test_browser_files_of_an_addon_without_a_face_are_served_before_sign_in(client, rel):
    answer = client.get("/plugins/no-face/" + rel)
    assert answer.status_code == 200 and answer.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("rel", ["plugin.json", "routes/a.py", "web/notes.json", "web/../routes/a.py"])
def test_the_rest_of_the_addon_stays_private(client, rel):
    answer = client.get("/plugins/no-face/" + rel)
    assert answer.status_code in (401, 404) and b"private" not in answer.data and b"No face" not in answer.data


def test_music_is_in_the_web_list_only_while_its_addon_is_on(client):
    import app.plugins.plugins as plugins
    app = client.application
    on = client.get("/api/plugins/assets").get_json()
    assert "music" in on["web"]
    assert "no-face" in on["web"]
    assert "plain" not in on["web"] and "plain" not in str(on)
    plugins.disable_plugin(app, "music")
    off = client.get("/api/plugins/assets").get_json()
    assert "music" not in off["web"]
    assert "no-face" in off["web"]
    plugins.enable_plugin(app, "music")
    assert "music" in client.get("/api/plugins/assets").get_json()["web"]


def test_what_an_addon_offers_the_page_is_listed_only_while_it_is_on(client):
    import app.plugins.plugins as plugins
    app = client.application
    assert client.get("/api/plugins/assets").get_json()["features"] == ["ptt-hotkey"]
    plugins.disable_plugin(app, "offers")
    assert client.get("/api/plugins/assets").get_json()["features"] == []
    plugins.enable_plugin(app, "offers")
    assert client.get("/api/plugins/assets").get_json()["features"] == ["ptt-hotkey"]


def test_the_addon_that_serves_the_hotkey_says_so():
    owners = [f.parent for f in (ROOT / "plugins").glob("*/plugin.json")
              if "ptt-hotkey" in json.loads(f.read_text()).get("page_features", [])]
    assert len(owners) == 1
    assert any("/hotkey" in f.read_text(errors="replace") for f in owners[0].glob("*.py"))


def test_menu_groups_name_no_page_of_an_addon_that_is_off(monkeypatch):
    import app.pages.canvas as canvas
    import app.pages.default_pages as default_pages
    from flask import Flask
    stored = {"pages": {"mine": {"filename": "mine.html"}, "crm": {"filename": "crm.html"}},
              "categories": {"a": {"name": "A", "pages": ["mine", "crm", "gone"]}, "b": {"name": "B"}}}
    monkeypatch.setattr(canvas, "_private_canvas_api_denied", lambda what: None)
    monkeypatch.setattr(canvas, "sync_canvas_manifest", lambda: stored)
    monkeypatch.setattr(default_pages, "is_page_plugin_enabled", lambda name, owners: name != "crm.html")
    app = Flask(__name__)
    app.register_blueprint(canvas.canvas_bp)
    got = app.test_client().get("/api/canvas/manifest?sync=1").get_json()
    assert list(got["pages"]) == ["mine"]
    assert got["categories"]["a"] == {"name": "A", "pages": ["mine", "gone"]}
    assert stored["categories"]["a"]["pages"] == ["mine", "crm", "gone"], "the stored list itself stays as it is"
