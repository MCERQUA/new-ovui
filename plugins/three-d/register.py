"""3D Asset Generation optional plugin registration."""
from __future__ import annotations


def register_three_d_plugin(app) -> None:
    import importlib as _ovui_hyph_importlib
    _ovui_hyph_mod = _ovui_hyph_importlib.import_module('plugins.three-d.meshy')
    meshy_bp = _ovui_hyph_mod.meshy_bp

    if meshy_bp.name not in app.blueprints:
        app.register_blueprint(meshy_bp)
