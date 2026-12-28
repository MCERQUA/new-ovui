"""The ChatGPT import writes into the workspace, which the agent can write too: no link is followed there."""
import importlib
import io
import json
import zipfile

import pytest
from flask import Flask


def _zip():
    node = {"n1": {"id": "n1", "parent": None, "children": [], "message": {
        "author": {"role": "user"}, "create_time": 1, "content": {"content_type": "text", "parts": ["hello there"]}}}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("conversations.json", json.dumps([{
            "title": "First talk", "conversation_id": "c1", "create_time": 1700000000, "current_node": "n1", "mapping": node}]))
    buf.seek(0)
    return buf


@pytest.fixture
def env(tmp_path, monkeypatch):
    mod = importlib.import_module("plugins.chatgpt-import.chatgpt_import")
    parser = importlib.import_module("plugins.chatgpt-import.chatgpt_parser")
    import app.files.paths as paths
    ws, up = tmp_path / "workspace", tmp_path / "uploads"
    ws.mkdir()
    up.mkdir()
    monkeypatch.setattr(mod, "WORKSPACE_DIR", ws)
    monkeypatch.setattr(mod, "IMPORT_DIR", ws / "memory" / "chatgpt-import")
    monkeypatch.setattr(mod, "UPLOADS_DIR", up)
    monkeypatch.setattr(paths, "UPLOADS_DIR", up)
    app = Flask(__name__)
    app.register_blueprint(mod.chatgpt_import_bp)
    return app.test_client(), ws, tmp_path, parser


def _post(client):
    return client.post("/api/import/chatgpt", data={"file": (_zip(), "export.zip")}, content_type="multipart/form-data")


def test_import_writes_lists_and_reads_back(env):
    client, ws, _tmp, _parser = env
    r = _post(client)
    assert r.status_code == 200 and r.get_json()["imported"] == 1, r.get_json()
    listed = client.get("/api/import/chatgpt/conversations").get_json()
    name = listed["conversations"][0]["filename"]
    assert (ws / "memory" / "chatgpt-import" / name).is_file()
    assert "hello there" in client.get(f"/api/import/chatgpt/conversation/{name}").get_json()["content"]
    assert client.get("/api/import/chatgpt/status").get_json()["has_import"] is True


def test_a_link_in_the_import_folder_is_never_read(env):
    client, ws, tmp, _parser = env
    secret = tmp / "secret.md"
    secret.write_text("the server's own file", encoding="utf-8")
    folder = ws / "memory" / "chatgpt-import"
    folder.mkdir(parents=True)
    (folder / "talk.md").symlink_to(secret)
    (folder / "index.json").symlink_to(secret)
    r = client.get("/api/import/chatgpt/conversation/talk.md")
    assert r.status_code >= 400 and "own file" not in r.get_data(as_text=True)
    assert client.get("/api/import/chatgpt/conversations").get_json()["conversations"] == []
    assert client.get("/api/import/chatgpt/status").get_json()["has_import"] is False


@pytest.mark.parametrize("link", ["memory", "memory/chatgpt-import", "memory/chatgpt-import/index.json"])
def test_an_import_never_writes_through_a_link(env, link):
    client, ws, tmp, _parser = env
    outside = tmp / "outside"
    if link.endswith("index.json"):
        outside.write_text("untouched", encoding="utf-8")
    else:
        outside.mkdir()
    (ws / link).parent.mkdir(parents=True, exist_ok=True)
    (ws / link).symlink_to(outside)
    assert _post(client).status_code == 500
    if outside.is_dir():
        assert list(outside.iterdir()) == []
    else:
        assert outside.read_text(encoding="utf-8") == "untouched"
