"""Maps & Census optional plugin registration."""
from __future__ import annotations


def register_maps_plugin(app) -> None:
    from plugins.maps.geo import geo_bp
    from plugins.maps.maps import maps_bp

    for bp in (maps_bp, geo_bp):
        if bp.name not in app.blueprints:
            app.register_blueprint(bp)
