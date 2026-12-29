"""Standalone speech, games and updates never guess the operator's host."""
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.fixture
def server():
    import app.main as main
    return main


def test_speech_falls_back_without_an_address(server, monkeypatch):
    from app.admin import services

    monkeypatch.delenv("PARAKEET_STT_URL", raising=False)
    with patch("requests.sessions.Session.request") as send:
        assert not services._local_stt_answers()
        assert server._parakeet_transcribe(b"sound") is None
        with server.app.test_request_context(method="POST", data={"audio": (BytesIO(b"sound"), "a.webm")}), \
                patch.object(server, "get_whisper_model") as model, patch("subprocess.run") as ffmpeg:
            ffmpeg.return_value.returncode = 0
            model.return_value.transcribe.return_value = ([SimpleNamespace(text="hello")], SimpleNamespace(duration=1))
            assert server.local_stt().get_json()["transcript"] == "hello"
        send.assert_not_called()


def test_no_local_speech_engine_explains_setup(server, monkeypatch):
    monkeypatch.setenv("PARAKEET_STT_URL", " ")
    with server.app.test_request_context(method="POST", data={"audio": (BytesIO(b"sound"), "a.webm")}), \
            patch.object(server, "get_whisper_model", side_effect=ImportError), \
            patch("requests.sessions.Session.request") as send, patch("subprocess.run"):
        response, status = server.local_stt()
        assert status == 503 and "PARAKEET_STT_URL" in response.get_json()["error"]
        send.assert_not_called()


def test_configured_parakeet_receives_the_recording(server, monkeypatch):
    from app.admin import services

    monkeypatch.setenv("PARAKEET_STT_URL", " https://speech.example/ ")
    with patch("requests.sessions.Session.request") as send:
        send.return_value.status_code = 200
        send.return_value.json.return_value = {"ok": True, "text": "hello"}
        assert services._local_stt_answers()
        assert server._parakeet_transcribe(b"sound") == "hello"
        assert [c.kwargs["url"] for c in send.call_args_list] == [
            "https://speech.example/health", "https://speech.example/transcribe"]


@pytest.mark.parametrize("route,endpoint", [
    ("games_api", "games"), ("games_stats_api", "stats"), ("games_systems_api", "systems"),
])
def test_games_require_a_catalog_or_explicit_server(server, monkeypatch, route, endpoint):
    monkeypatch.delenv("GAME_SERVER_URL", raising=False)
    view = getattr(server, route)
    with server.app.test_request_context("/?genre=arcade"), patch.object(server, "_load_game_catalog") as load, \
            patch("requests.get") as get:
        load.return_value = None
        response, status = view()
        assert status == 503 and "GAME_SERVER_URL" in response.get_json()["error"]
        get.assert_not_called()
        monkeypatch.setenv("GAME_SERVER_URL", " https://games.example/library/ ")
        load.return_value = []
        assert view().status_code == 200
        get.assert_not_called()
        load.return_value = None
        get.return_value = SimpleNamespace(status_code=200, content=b"[]")
        assert view().status_code == 200
        assert get.call_args.args[0] == f"https://games.example/library/api/{endpoint}"


def test_update_without_checkout_only_offers_instructions(server, monkeypatch, tmp_path):
    monkeypatch.setenv("CLIENT_NAME", "demo")
    monkeypatch.setattr(server, "__file__", str(tmp_path / "app" / "main.py"))
    with server.app.test_request_context(method="POST"), patch.object(server, "_get_latest_release_info", return_value=None), \
            patch("requests.post") as send, patch.object(server, "_self_update") as update:
        assert server.trigger_update().get_json()["status"] == "manual"
        send.assert_not_called()
        update.assert_not_called()


def test_unconfigured_speech_health_explains_the_missing_setting(monkeypatch):
    from app.admin import services

    monkeypatch.delenv("PARAKEET_STT_URL", raising=False)
    monkeypatch.setattr(services, "_live", {})
    with patch("requests.get") as send:
        health = next(row["health"] for row in services._stt_descriptors() if row["id"] == "whisper")
        assert not health["healthy"] and "PARAKEET_STT_URL" in health["error"]
        send.assert_not_called()
