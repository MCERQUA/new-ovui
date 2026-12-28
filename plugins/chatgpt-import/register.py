"""ChatGPT Import optional plugin registration."""
from __future__ import annotations


def register_chatgpt_import_plugin(app) -> None:
    import importlib as _ovui_hyph_importlib
    _ovui_hyph_mod = _ovui_hyph_importlib.import_module('plugins.chatgpt-import.chatgpt_import')
    chatgpt_import_bp = _ovui_hyph_mod.chatgpt_import_bp

    if chatgpt_import_bp.name not in app.blueprints:
        app.register_blueprint(chatgpt_import_bp)
