"""Use the real inspector, toggle route and helper state file together."""
import threading

import pytest
from werkzeug.serving import make_server

from test_jamflow_day_reflection_helper import _write_settings
from test_jamflow_tabs_and_builder import _make_app, _make_board, _start_fake_http


def test_switch_is_a_saved_setting_separate_from_helper_health(tmp_path):
    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()
    api = "/plugins/jamflow/api/watch"
    standing = client.get(f"{api}/status").get_json()["standing"]
    assert {key for key, value in standing.items() if "schedule_enabled" in value} == {
        "helper:reminders", "helper:day-reflection",
    }
    for helper in ("reminders", "day-reflection"):
        assert standing[f"helper:{helper}"]["schedule_enabled"] is False
        result = client.post(f"{api}/helper/{helper}/toggle", json={"enabled": True}).get_json()
        assert result["standing"]["schedule_enabled"] is True
        assert result["standing"]["helper_state"] == ("awake" if helper == "reminders" else "asleep")

    _, reopened = _make_board(tmp_path)
    assert reopened.node_detail("helper:day-reflection")["standing"]["schedule_enabled"] is True
    assert reopened.node_detail("helper:reminders")["standing"]["schedule_enabled"] is True
    # A stop overrides a previously saved enable even for callers that only set switched_off.
    paused = reopened.set_helper_state("reminders", switched_off=True)["standing"]
    assert paused["schedule_enabled"] is False
    assert paused["helper_state"] == "switched_off"


def test_playwright_wake_and_stop_helpers_from_watch(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    for var in ("AGENT_BRIDGE_URL", "STT_API_URL", "SUPERTONIC_API_URL", "LOCAL_LLM_URL", "OLLAMA_HOST", "VLLM_API_URL"):
        monkeypatch.delenv(var, raising=False)
    bridge, bridge_url = _start_fake_http()
    _, board = _make_board(tmp_path, bridge_url=bridge_url)
    server = make_server("127.0.0.1", 0, _make_app(board), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{server.server_port}/plugins/jamflow/")
            page.click("#mode-watch")
            panel = page.locator("#watch-inspector")
            switch = panel.get_by_role("switch")

            def inspect(helper):
                page.locator(f'.wnode[data-id="helper:{helper}"] .nm').click(timeout=8000)
                pw.expect(panel.locator(".tid")).to_contain_text(f"helper:{helper}")

            inspect("reminders")
            pw.expect(switch).to_have_attribute("aria-checked", "false")
            # A rejected save must leave the last known value and a working retry.
            page.route("**/helper/reminders/toggle", lambda route: route.fulfill(
                status=403, json={"error": "Admin access required"}), times=1)
            switch.click()
            pw.expect(panel.get_by_role("alert")).to_contain_text("Admin access required")
            pw.expect(switch).to_have_attribute("aria-checked", "false")
            pw.expect(switch).to_be_enabled()
            switch.press("Space")
            pw.expect(switch).to_have_attribute("aria-checked", "true")
            pw.expect(panel.locator(".wnow").first).to_contain_text("awake")
            inspect("day-reflection")
            pw.expect(switch).to_have_attribute("aria-checked", "false")
            switch.click()
            pw.expect(switch).to_have_attribute("aria-checked", "true")
            pw.expect(panel.locator(".wnow").first).to_contain_text("time zone")
            _write_settings(board)
            for helper in ("reminders", "day-reflection"):
                inspect(helper)
                pw.expect(panel.locator(".wnow").first).to_contain_text("awake")
                pw.expect(switch).to_have_attribute("aria-checked", "true")
                switch.click()
                pw.expect(switch).to_have_attribute("aria-checked", "false")
                pw.expect(panel.locator(".wnow").first).to_contain_text("PAUSED")
                assert board.node_detail(f"helper:{helper}")["standing"]["helper_state"] == "switched_off"
            inspect("workspace-backup")
            pw.expect(panel).to_contain_text("read-only")
            pw.expect(switch).to_have_count(0)
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        bridge.shutdown()
        bridge.server_close()
