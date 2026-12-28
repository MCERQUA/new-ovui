"""Plain-words notice when no AI model key is set yet.

The install wizard may be left without a model key. The app then still starts
and says, in plain words, that no model is connected yet, instead of waiting
for the agent to fail with a login error.
"""

import os

NO_MODEL_MESSAGE = (
    "No model is connected by key yet. Add your model key in the .env file "
    "(AGENT_MODEL_KEY) and restart OpenVoiceUI. If you signed in inside the "
    "agent container with your own account, no key is needed."
)


def model_configured(env=None):
    """True when a model key for the built-in agent is present."""
    source = os.environ if env is None else env
    return bool(str(source.get("AGENT_MODEL_KEY", "") or "").strip())


def startup_notice(env=None):
    """The notice to show at startup, or an empty string when a model is set."""
    return "" if model_configured(env) else NO_MODEL_MESSAGE
