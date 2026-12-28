# OpenVoiceUI Plugins

Every plugin is one folder under `plugins/` with a `plugin.json` manifest and a short `README.md`.
Plugins add pages, routes, faces, voices, tools, and agent gateways without changing the core in `app/`.

The built-in agent is the one in `agent/`: any command line agent running in a tmux session,
reached over its bridge. The default gateway plugin is `plugins/tmux-agent/`.
OpenClaw and Hermes are add-ons in `plugins/openclaw/` and `plugins/hermes-agent/`.
The other bundled gateways are `plugins/openrouter/` and the echo reference `plugins/example-gateway/`.

Pages, faces, routes, and other plugin kinds are described in
[the plugin system](../docs/extending/plugin-system.md). The agent container is described in
[the agent in tmux](../docs/how-it-works/agent-in-tmux.md).

## Gateway plugins

A gateway connects a voice turn to a model or agent. When the active profile names no gateway,
the app uses `AGENT_GATEWAY` if set, otherwise `tmux-agent`.

### Quick start

Copy `plugins/example-gateway/` to a new folder under `plugins/`, change its plugin id and
class name to match, then restart the app. The app scans plugin folders for `plugin.json` at
startup.

### Plugin structure

A gateway plugin needs:

```
plugin.json    manifest
gateway.py     class that subclasses GatewayBase
```

It may also have a `README.md`, a `requirements.txt`, or other files. Extra Python packages
are not installed automatically; install them in the environment that runs the app.

### plugin.json

```json
{
  "id": "my-gateway",
  "name": "My LLM Gateway",
  "version": "1.0.0",
  "provides": "gateway",
  "gateway_class": "Gateway",
  "requires_env": ["MY_API_KEY"],
  "description": "Short description of what this gateway connects to."
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `id` | yes | Unique slug used as the routing key |
| `name` | no | Display name |
| `version` | no | Plugin version |
| `provides` | yes | Must be `"gateway"` for a gateway plugin |
| `gateway_class` | no | Class name in `gateway.py` (default `Gateway`) |
| `requires_env` | no | Environment variables that must be set; the plugin is skipped if any are missing |
| `description` | no | Short description shown in the admin page |

### gateway.py

```python
import os, queue

from app.talk.gateways.base import GatewayBase


class Gateway(GatewayBase):

    gateway_id = "my-gateway"   # must match plugin.json "id"
    persistent = False          # True if you keep a live connection

    def is_configured(self) -> bool:
        return bool(os.getenv("MY_API_KEY"))

    def stream_to_queue(self, event_queue, message, session_key,
                        captured_actions=None, **kwargs) -> None:
        if captured_actions is None:
            captured_actions = []
        try:
            # Call your model or agent here.
            response_text = call_my_llm(message)

            # Optional: stream tokens for lower latency speech.
            for token in response_text.split():
                event_queue.put({"type": "delta", "text": token + " "})

            # Required final event.
            event_queue.put({
                "type": "text_done",
                "response": response_text,
                "actions": captured_actions,
            })
        except Exception as exc:
            event_queue.put({"type": "error", "error": str(exc)})
```

`gateway_id` must match the manifest `id`. `persistent` is `True` only when the gateway
keeps a live connection.

### Event protocol

`stream_to_queue()` puts these events on the queue in order:

| Event | When | Fields |
|-------|------|--------|
| `handshake` | Optional, before the first delta | `ms`: connection latency |
| `delta` | One or more while streaming | `text`: next token |
| `action` | Optional, on tool calls or lifecycle events | `action`: event dict |
| `text_done` | Required once at the end | `response`: text or `None`; `actions`: list |
| `error` | Instead of `text_done` on failure | `error`: message |

Two optional flags on a failed or silent turn:

- `not_accepted`: set it only when the message was refused before the agent accepted it, so the
  turn may be retried. Leave it out when in doubt.
- `deferred`: set it on `text_done` with an empty `response` when the gateway ends the turn on
  purpose and will send the words later through its push channel. Do not use it for a failure.

### Routing through a profile

In a profile's `adapter_config`, set `gateway_id` to your gateway:

```json
{
  "adapter_config": {
    "gateway_id": "my-gateway",
    "sessionKey": "my-session-1"
  }
}
```

### Inter-agent calls

One gateway can call another registered gateway with `gateway_manager.ask()`:

```python
from app.talk.gateway_manager import gateway_manager

# Inside your gateway's stream_to_queue():
summary = gateway_manager.ask("tmux-agent", "Summarise this: " + long_text, session_key)
```

`ask()` returns the response text, or an empty string on an error.

## From the example in the tree

- `plugins/example-gateway/plugin.json` and `plugins/example-gateway/gateway.py` — echo gateway.
- `plugins/tmux-agent/plugin.json` and `plugins/tmux-agent/gateway.py` — the default agent bridge
  gateway; the bridge itself is `agent/bridge.py`.
- `plugins/openclaw/plugin.json` — OpenClaw add-on.
- `plugins/hermes-agent/plugin.json` — Hermes Agent add-on; see also
  `plugins/hermes-agent/README.md`.
- `plugins/openrouter/plugin.json` — OpenRouter gateway add-on.

Bundled plugins live in `plugins/` and are tracked in the repository.
