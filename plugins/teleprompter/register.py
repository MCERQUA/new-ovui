"""Teleprompter optional plugin registration."""
from __future__ import annotations


def register_teleprompter_plugin(app) -> None:
    from plugins.teleprompter.teleprompter import teleprompter_bp

    if teleprompter_bp.name not in app.blueprints:
        app.register_blueprint(teleprompter_bp)
