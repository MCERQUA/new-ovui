"""Watch uses one live graph and three independent arrangements."""
import itertools
import threading

import pytest

from test_jamflow_tabs_and_builder import _make_app, _make_board, make_server

URL = "/plugins/jamflow/api/watch/layout"


def test_generated_views_cover_graph_without_collisions(tmp_path):
    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()
    ids = {n["id"] for n in board.build_graph()["nodes"]}
    made = client.get(URL).get_json()["made"]
    assert set(made) == {"tidy", "flow"}
    assert made["tidy"]["positions"] != made["flow"]["positions"]
    for view in made.values():
        assert set(view["positions"]) == ids
        assert sorted(i for t in view["titles"] for i in t["ids"]) == sorted(ids)
        boxes = [dict(p, w=190, h=64) for p in view["positions"].values()] + view["titles"]
        for a, b in itertools.combinations(boxes, 2):
            assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                    or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])
    flow = made["flow"]["positions"]
    assert flow["core:voice-in"]["x"] < flow["core:app"]["x"] < flow["core:agent"]["x"]


def test_move_restart_reset_and_bad_writes(tmp_path):
    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()
    url = URL + "?view=tidy"
    mine = {"core:app": {"x": 430, "y": 390}}
    move = {"view": "tidy", "cards": {"core:app": {"x": -210, "y": 195}}}
    assert client.put(url, json=move).status_code == 423
    client.post(URL + "/lock", json={"locked": False})
    assert client.put(URL, json={"positions": mine}).status_code == 200
    initial = client.get(URL).get_json()["made"]
    for bad in [[], {"positions": {}}, dict(move, view="flow"), dict(move, reset=True),
                dict(move, cards={"unknown": mine["core:app"]}),
                dict(move, cards={"core:app": {"x": True, "y": 4}}),
                dict(move, cards={"core:app": {"x": float("inf"), "y": 4}})]:
        assert client.put(url, json=bad).status_code == 400
    assert client.put(url, json=move).status_code == 200
    _, restarted = _make_board(tmp_path)
    client = _make_app(restarted).test_client()
    data = client.get(URL).get_json()
    assert data["positions"] == mine
    assert data["made"]["flow"] == initial["flow"]
    assert data["made"]["tidy"]["positions"] == {**initial["tidy"]["positions"], **move["cards"]}
    reset = client.put(url, json={"view": "tidy", "reset": True})
    assert reset.get_json()["made"] == initial["tidy"]
    assert client.get(URL).get_json()["positions"] == mine


def test_switch_live_views_in_browser(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    _, board = _make_board(tmp_path)
    server = make_server("127.0.0.1", 0, _make_app(board), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/plugins/jamflow/")
            page.click("#mode-watch")
            page.wait_for_selector("#watch-views.on")
            for view in ["tidy", "flow", "mine"]:
                selector = f"#watch-views button[data-view={view}]"
                page.click(selector)
                page.wait_for_selector(selector + ".active")
                page.wait_for_selector(".wvt", state="detached" if view == "mine" else "visible")
                assert ("view=" + view in page.url) == (view != "mine")
            page.click("#btn-watch-lock.locked")
            page.wait_for_selector("#btn-watch-lock.unlocked")
            page.keyboard.press("3")
            page.wait_for_selector(".wvt")
            handle = page.locator('.wnode[data-id="core:app"] .node-head').bounding_box()
            x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2
            with page.expect_response(lambda r: r.url.endswith("/layout?view=flow")) as saved:
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x + 32, y + 16, steps=4)
                page.mouse.up()
            assert saved.value.ok
            assert saved.value.json()["saved"] == 1
            assert board.get_layout()["positions"] == {}
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_graph_growth_and_damaged_view_are_isolated(tmp_path, monkeypatch):
    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()
    graph = board.build_graph()
    monkeypatch.setattr(board, "build_graph", lambda: graph)
    client.post(URL + "/lock", json={"locked": False})
    cards = {"core:app": {"x": -320, "y": 80}}
    url = URL + "?view=flow"
    assert client.put(url, json={"view": "flow", "cards": cards}).status_code == 200
    before = client.get(URL).get_json()["made"]
    graph["nodes"].append({"id": "helper:new", "zone": "helpers", "x": 0, "y": 0})
    made = client.get(URL).get_json()["made"]
    for name, view in made.items():
        assert before[name]["positions"].items() <= view["positions"].items()
        new = view["positions"]["helper:new"]
        assert any("helper:new" in t["ids"] for t in view["titles"] if t["id"] == "helpers")
        for old in before[name]["positions"].values():
            assert abs(new["x"] - old["x"]) >= 190 or abs(new["y"] - old["y"]) >= 64
    assert client.get(URL).get_json()["made"] == made
    assert made["flow"]["positions"]["core:app"] == cards["core:app"]
    path = board.state_dir / "layout-flow.json"
    path.write_text("{", encoding="utf-8")
    response = client.get(URL).get_json()
    assert "flow" in response["error"]
    assert response["made"]["tidy"] == made["tidy"]
    assert client.put(url, json={"view": "flow", "cards": cards}).status_code == 503
    assert path.read_text() == "{"
    assert client.put(url, json={"view": "flow", "reset": True}).status_code == 200
    assert client.get(URL).get_json()["error"] == {}
