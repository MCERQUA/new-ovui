"""Camera Capture & Job Albums optional plugin registration."""
from __future__ import annotations


def register_capture_plugin(app) -> None:
    from plugins.capture.capture import capture_bp

    if capture_bp.name not in app.blueprints:
        app.register_blueprint(capture_bp, url_prefix="/api/capture")
