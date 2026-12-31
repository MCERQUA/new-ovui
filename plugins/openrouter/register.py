"""Plugin-owned pieces of the plugin interface."""
from app.plugins.plugins import register_hook

_APP_DIRECTORY_ENTRY = {"id": "openrouter", "name": "OpenRouter", "cat": "Design, music, video and creator tools", "does": "Your agent can make or manage your creative work there.", "sites": ["openrouter.ai"], "steps": ["Create an account and add credits.", "Create an API key, with a credit limit.", "Copy it at once."], "link": "https://openrouter.ai/docs/api_reference/authentication", "read": "2026-12-23", "state": "try"}


def register_openrouter_hooks(app=None):
    register_hook("app_directory_apps", lambda: [dict(_APP_DIRECTORY_ENTRY)])
