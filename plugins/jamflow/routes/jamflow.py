"""Flask blueprint for the JamFlow plugin (/plugins/jamflow).

Admin-only (exact same authorization check as /admin), server-stored layout,
and the 7 /api/watch/* endpoints under /plugins/jamflow/api/watch/.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import queue
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, current_app, g, jsonify, redirect, request, send_from_directory, stream_with_context

from app.plugins.plugins import register_startup_hook

logger = logging.getLogger(__name__)

PLUGIN_DIR = Path(__file__).resolve().parent.parent
UI_DIR = PLUGIN_DIR / "ui"
ALLOWED_UI_FILES = frozenset({
    "style.css",
    "watch.css",
    "watch-views.css",
    "tabs.css",
    "watch.js",
    "watch-views.js",
    "tabs.js",
    "builder.js",
})

# Load sibling board.py cleanly regardless of sys.path
_BOARD_SPEC = importlib.util.spec_from_file_location("plugin_jamflow_board", str(PLUGIN_DIR / "board.py"))
_BOARD_MOD = importlib.util.module_from_spec(_BOARD_SPEC)
_BOARD_SPEC.loader.exec_module(_BOARD_MOD)
JamFlowBoard = _BOARD_MOD.JamFlowBoard

_board_instance: Any = None


def get_board() -> Any:
    global _board_instance
    configured = current_app.config.get("JAMFLOW_BOARD")
    if configured is not None:
        return configured
    if _board_instance is None:
        _board_instance = JamFlowBoard()
    return _board_instance


jamflow_bp = Blueprint("jamflow", __name__, url_prefix="/plugins/jamflow")


def _start_schedule():
    """Called by the server when it starts (not by tests that only build the app)."""
    global _board_instance
    if _board_instance is None:
        _board_instance = JamFlowBoard()
    _board_instance.start_schedule()
    return _board_instance.stop_schedule


register_startup_hook("jamflow_schedule", _start_schedule)


@jamflow_bp.before_request
def _require_signed_in_admin():
    """Enforce the exact same signed-in admin check as /admin (app/factory.py)."""
    if not current_app.config.get("CLERK_AUTH_ENABLED"):
        return None
    user_id = getattr(g, "clerk_user_id", None)
    is_api = request.path.startswith("/plugins/jamflow/api/")
    if not user_id:
        if is_api:
            return jsonify({"error": "Authentication required", "code": "auth_required"}), 401
        try:
            from app.people.sign_in_page import signed_out_answer
            return signed_out_answer()
        except Exception:
            return jsonify({"error": "Authentication required"}), 401
    from app.people.auth import is_admin_user
    if not is_admin_user(user_id):
        logger.warning("JamFlow plugin authz denied: user_id=%s path=%s", user_id, request.path)
        if is_api:
            return jsonify({"error": "Admin access required", "code": "admin_required"}), 403
        return redirect("/")
    return None


@jamflow_bp.route("/")
@jamflow_bp.route("")
def jamflow_index():
    return send_from_directory(str(UI_DIR), "index.html")


@jamflow_bp.route("/ui/<path:filename>")
def jamflow_ui_asset(filename: str):
    if filename not in ALLOWED_UI_FILES:
        return jsonify({"error": "not_found"}), 404
    return send_from_directory(str(UI_DIR), filename)


# ── The 7 JamFlow watch endpoints under /plugins/jamflow/api/watch/ ──────────

@jamflow_bp.route("/api/watch/graph", methods=["GET"])
def api_watch_graph():
    return jsonify(get_board().snapshot())


@jamflow_bp.route("/api/watch/status", methods=["GET"])
def api_watch_status():
    return jsonify(get_board().status_only())


@jamflow_bp.route("/api/watch/events", methods=["GET"])
def api_watch_events():
    board = get_board()
    q = board.subscribe()
    once = request.args.get("once") == "1"
    try:
        backlog = max(0, min(300, int(request.args.get("backlog", "0"))))
    except ValueError:
        backlog = 0

    def _message(ev_name, payload):
        # The map reads what happens as plain messages; the standing of all nodes is a named event.
        head = "" if ev_name == "fire" else f"event: {ev_name}\n"
        return f"{head}data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    def _gen():
        try:
            yield _message("status", board.status_only())
            for ev in board.recent_events(backlog):
                yield _message("fire", ev)
            if once:
                return
            while True:
                try:
                    ev_name, payload = q.get(timeout=15.0)
                    yield _message(ev_name, payload)
                except queue.Empty:
                    yield ": keepalive\n\n"
        finally:
            board.unsubscribe(q)

    return Response(
        stream_with_context(_gen()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@jamflow_bp.route("/api/watch/layout", methods=["GET", "PUT", "DELETE"])
def api_watch_layout():
    board = get_board()
    if request.method in ("GET", "HEAD"):
        return jsonify(board.watch_layouts())
    views = request.args.getlist("view")
    if request.method == "DELETE":
        if views:
            return jsonify({"error": "Only Mine resets without a body"}), 400
        return board.edit_view("mine", {})
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Layout object required"}), 400
    if views:
        if len(views) != 1 or views[0] not in ("tidy", "flow") or data.get("view") != views[0]:
            return jsonify({"error": "Expected matching view names"}), 400
        return board.edit_view(views[0], data)
    if set(data) != {"positions"} or not isinstance(data["positions"], dict):
        return jsonify({"error": "positions object required"}), 400
    try:
        return jsonify(board.save_layout(data["positions"]))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@jamflow_bp.route("/api/watch/layout/lock", methods=["GET", "POST"])
def api_watch_layout_lock():
    board = get_board()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict) or not isinstance(data.get("locked"), bool):
            return jsonify({"error": "Expected a boolean lock state"}), 400
        return jsonify(board.set_lock(data["locked"]))
    layout = board.get_layout()
    return jsonify({"locked": layout["locked"], "saved": layout["saved"], "can_unlock": True})


@jamflow_bp.route("/api/watch/node/<path:node_id>", methods=["GET"])
def api_watch_node(node_id: str):
    detail = get_board().node_detail(node_id)
    if detail is None:
        return jsonify({"error": "node_not_found"}), 404
    return jsonify(detail)


def _number(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(request.args.get(name, default))))
    except ValueError:
        return default


def _or_404(answer, error: str):
    return (jsonify({"error": error}), 404) if answer is None else jsonify(answer)


@jamflow_bp.route("/api/watch/node/<path:node_id>/history", methods=["GET"])
def api_watch_node_history(node_id: str):
    return _or_404(get_board().get_node_history(node_id, days=_number("days", 30, 1, 90)), "node_not_found")


@jamflow_bp.route("/api/watch/node/<path:node_id>/log", methods=["GET"])
def api_watch_node_log(node_id: str):
    return _or_404(get_board().get_node_log(node_id, n=_number("n", 200, 1, 5000), src=_number("src", 0, 0, 9)), "node_not_found")


@jamflow_bp.route("/api/watch/node/<path:node_id>/doc", methods=["GET"])
def api_watch_node_doc(node_id: str):
    return _or_404(get_board().get_node_doc(node_id, request.args.get("which", "inspection")), "node_not_found")


@jamflow_bp.route("/api/watch/custody/<event_id>", methods=["GET"])
def api_watch_custody(event_id: str):
    return _or_404(get_board().get_custody(event_id), "event_not_kept")


@jamflow_bp.route("/api/watch/history/summary", methods=["GET"])
def api_watch_history_summary():
    return jsonify(get_board().get_history_summary(days=_number("days", 7, 1, 90), top=_number("top", 15, 1, 100)))


# ── Helper controls (wake / switch off / run now) ────────────────────────────

@jamflow_bp.route("/api/watch/helper/<helper_id>/toggle", methods=["POST"])
def api_helper_toggle(helper_id: str):
    data = request.get_json(silent=True) or {}
    try:
        res = get_board().set_helper_state(
            helper_id,
            enabled=data.get("enabled"),
            switched_off=data.get("switched_off"),
            connect=data.get("connect"),
        )
    except KeyError:
        return jsonify({"error": "unknown_helper"}), 404
    return jsonify(res)


@jamflow_bp.route("/api/watch/helper/<helper_id>/run", methods=["POST"])
def api_helper_run(helper_id: str):
    try:
        res = get_board().run_helper(helper_id)
    except KeyError:
        return jsonify({"error": "unknown_helper"}), 404
    return jsonify(res)


# ── Local-install tab views (Overview, Agents, Machines, Local AI, Alerts, Numbers) ─

@jamflow_bp.route("/api/overview", methods=["GET"])
def api_overview():
    return jsonify(get_board().get_overview())


@jamflow_bp.route("/api/agents", methods=["GET"])
def api_agents():
    return jsonify(get_board().get_agents())


@jamflow_bp.route("/api/machines", methods=["GET"])
def api_machines():
    return jsonify(get_board().get_machines())


@jamflow_bp.route("/api/local-ai", methods=["GET"])
def api_local_ai():
    return jsonify(get_board().get_local_ai())


@jamflow_bp.route("/api/alerts", methods=["GET"])
def api_alerts():
    return jsonify(get_board().get_alerts())


@jamflow_bp.route("/api/numbers", methods=["GET"])
def api_numbers():
    return jsonify(get_board().get_numbers())


# ── Flow Builder API (persisted under runtime/jamflow/workflows/) ────────────

@jamflow_bp.route("/api/builder/catalog", methods=["GET"])
def api_builder_catalog():
    return jsonify(get_board().get_builder_catalog())


@jamflow_bp.route("/api/builder/workflows", methods=["GET", "POST"])
def api_builder_workflows():
    board = get_board()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        try:
            wf, warnings = board.create_workflow(data)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        resp: dict[str, Any] = {"workflow": wf, "warnings": warnings}
        sched = board.get_workflow_schedule(wf["id"])
        if sched is not None:
            resp["schedule"] = sched
        return jsonify(resp), 201
    return jsonify({"workflows": board.list_workflows()})


@jamflow_bp.route("/api/builder/workflows/<wf_id>", methods=["GET", "PUT"])
def api_builder_workflow_item(wf_id: str):
    board = get_board()
    if request.method == "PUT":
        data = request.get_json(silent=True) or {}
        try:
            wf, warnings = board.update_workflow(wf_id, data)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        resp: dict[str, Any] = {"workflow": wf, "warnings": warnings}
        sched = board.get_workflow_schedule(wf["id"])
        if sched is not None:
            resp["schedule"] = sched
        return jsonify(resp)
    try:
        found = board.get_workflow(wf_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if found is None:
        return jsonify({"error": "workflow_not_found"}), 404
    return jsonify(found)


@jamflow_bp.route("/api/builder/workflows/<wf_id>/run", methods=["POST"])
def api_builder_workflow_run(wf_id: str):
    board = get_board()
    try:
        rec = board.run_workflow(wf_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if rec is None:
        return jsonify({"error": "workflow_not_found"}), 404
    resp: dict[str, Any] = {"run": rec}
    sched = board.get_workflow_schedule(wf_id)
    if sched is not None:
        resp["schedule"] = sched
    return jsonify(resp)


@jamflow_bp.route("/api/builder/import/image", methods=["POST"])
def api_builder_import_image():
    """Accept only an explicit Builder upload, never a URL or filesystem path."""
    from plugins.jamflow import picture_import as picture

    if request.headers.get("X-JamFlow-Write") != "1":
        return jsonify(error="Use Import picture in Builder."), 403
    if request.mimetype not in picture.FORMATS:
        return jsonify(error="Choose a PNG, JPEG or WebP diagram."), 415
    if request.content_length is None or request.content_length > picture.MAX_PICTURE_BYTES:
        return jsonify(error="Choose a picture up to 8 MiB."), 413
    try:
        image = picture.prepare_picture(request.get_data(cache=False), request.mimetype)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    try:
        text = picture.read_diagram(image)
    except Exception:
        return jsonify(error="Vision unavailable. Check the install’s vision settings and retry."), 503
    try:
        diagram, placeholders, skipped = picture.parse_diagram(text)
        workflow, warnings = get_board().create_workflow(diagram)
    except (ValueError, RecursionError):
        return jsonify(error="No usable workflow found. Try a clearer diagram."), 422
    return jsonify(workflow=workflow, placeholders=placeholders, skipped_links=skipped, warnings=warnings), 201
