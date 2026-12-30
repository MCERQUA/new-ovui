"""Business add-on registration for OpenVoiceUI.

Registers the business backend (/api/biz/v1), /jb/v1/ page SDK, /hub/ UI,
hub connectors, intake, and forms blueprints plus the core extension hooks
so core modules never import from plugins/business directly.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _resolve_appearance_dir(hosted: bool):
    from plugins.business.biz.store import resolve_location
    _tenant, db_dir = resolve_location(hosted=hosted)
    return db_dir


def register_business_hooks() -> None:
    """Register stateless provider hooks on app.plugins.plugins without binding a Flask app."""
    from plugins.business import biz_routes as _biz
    from plugins.business import hub_connectors as _hub_connectors
    from plugins.business.biz import home_refresh as _home_refresh
    from plugins.business.biz import sandbox as _sandbox
    from app.plugins.plugins import register_hook, register_startup_hook

    register_hook("api_key_sandbox_check", _sandbox.for_key)
    register_hook("canvas_platform_page_names", _biz.platform_page_names)
    register_hook("canvas_shell_injection", _biz.shell_injection)
    register_hook("conversation_system_sections", _biz.active_company_sections)
    register_hook("managed_connector_tenant", _hub_connectors._resolve_tenant)
    register_hook("managed_connector_state", _hub_connectors._connector_state)
    register_hook("appearance_storage_dir", _resolve_appearance_dir)
    register_hook("staff_origin_auth", _biz)
    register_startup_hook("business_home_refresh", _home_refresh.start_background,
                          stop=_home_refresh.stop_background)


def bind_business_app(app) -> None:
    """Attach staff-origin before/after request hooks to a Flask app (idempotent)."""
    from plugins.business.biz_routes import staff_host_gate, staff_host_headers

    register_business_hooks()
    before_funcs = app.before_request_funcs.setdefault(None, [])
    if staff_host_gate not in before_funcs:
        # Staff origin gate must run before other request guards (gate-4 R1).
        before_funcs.insert(0, staff_host_gate)
    after_funcs = app.after_request_funcs.setdefault(None, [])
    if staff_host_headers not in after_funcs:
        # Staff origin headers run last of all (index 0 runs last in Flask after_request).
        after_funcs.insert(0, staff_host_headers)


def register_business_plugin(app) -> None:
    """Register all business blueprints and hooks on the Flask app."""
    from plugins.business.biz_routes import biz_bp, jb_sdk_bp, register_ext_biz_routes
    from plugins.business.forms import forms_bp
    from plugins.business.hub import hub_bp
    from plugins.business.hub_connectors import hub_connectors_bp
    from plugins.business.intake import intake_bp

    bind_business_app(app)
    register_ext_biz_routes()
    for bp in (intake_bp, forms_bp, biz_bp, jb_sdk_bp, hub_bp, hub_connectors_bp):
        if bp.name not in app.blueprints:
            app.register_blueprint(bp)
            logger.info("[Plugin:business] Registered blueprint: %s", bp.name)
