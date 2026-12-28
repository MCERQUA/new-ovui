# AGENTS.md

Orientation for AI coding agents working in the OpenVoiceUI repository.

Read these first:

- [CONTRIBUTING.md](CONTRIBUTING.md) — process, branches, and pull request rules.
- [how-it-works/structure.md](how-it-works/structure.md) — what each folder is for.
- [how-it-works/architecture.md](how-it-works/architecture.md) — how the pieces fit together.
- [how-it-works/vision.md](how-it-works/vision.md) — what the project is and is not.

If this file conflicts with CONTRIBUTING.md, CONTRIBUTING.md wins.

## What this project is

OpenVoiceUI is a voice and canvas shell. The server is Python in `app/`; the screen is vanilla
JavaScript in `web/` with no build step.

The built-in agent is the one in `agent/`: any command line agent running in a tmux session,
reached over its bridge. OpenClaw and Hermes are add-ons in `plugins/`. The built-in gateway
plugin is `plugins/tmux-agent/`.

## Repository map

| Path | What lives there |
|---|---|
| `app/` | Flask server, one Python package |
| `app/main.py`, `app/factory.py` | Server entry point and application factory |
| `app/talk/` | Conversation turns, gateways, providers, voices, transcripts |
| `app/talk/gateways/base.py` | `GatewayBase`, the interface every agent gateway implements |
| `app/talk/gateway_manager.py` | Finds gateway plugins and routes turns to them |
| `app/talk/providers/` | Provider base classes and registry for LLM/STT/TTS |
| `app/talk/voices/` | Server-side TTS providers and their configuration |
| `app/pages/` | Canvas pages, versions, styles, and faces |
| `app/people/` | Sign-in, profiles, and first start |
| `app/keys/` | Key storage |
| `app/connect/` | Connectors and MCP |
| `app/plugins/` | Finds, loads, and manages plugins |
| `app/files/` | Disk reads, writes, paths, and storage |
| `app/safety/` | Limits, headers, and log redaction |
| `app/admin/` | Admin server routes, health, and updates |
| `app/config/` | Default configuration and loaders |
| `web/` | Browser screen, plain ES modules |
| `web/index.html`, `web/main.js` | Page shell and module entry |
| `web/core/` | Event bus, event bridge, voice session, shared state |
| `web/shell/` | Orchestrator, adapter registry, bridges |
| `web/talk/` | Browser adapters, speech recognition, TTS playback |
| `web/ui/`, `web/face/`, `web/start/` | Interface parts, faces, shipped canvas pages |
| `web/styles/`, `web/static/`, `web/fonts/`, `web/admin/` | Styles, static files, fonts, admin page |
| `agent/` | Agent container: `agent/Dockerfile`, `agent/entrypoint.sh`, `agent/bridge.py`, `agent/say` |
| `agent/clis/` | One JSON file per command line agent, starting with `agent/clis/claude.json` |
| `agent/AGENT.md` | Instructions placed in front of the agent |
| `agent/skills/` | Skills the agent can use |
| `plugins/` | One folder per optional plugin, each with a `plugin.json` manifest |
| `plugins/tmux-agent/` | Default gateway plugin for the agent container |
| `plugins/openclaw/`, `plugins/hermes-agent/` | OpenClaw and Hermes add-ons |
| `plugins/openrouter/` | OpenRouter gateway add-on |
| `plugins/example-gateway/` | Reference gateway plugin |
| `install/` | Container, npm, Pinokio, and server installers |
| `docs/` | Documentation |
| `tests/` | pytest suite |
| `tools/` | Developer tools |

Top-level files: `compose.yml`, `Dockerfile`, `requirements.txt`, `.env.example`, `package.json`,
`README.md`, `LICENSE`.

## Running and testing

With Docker, copy `.env.example` to a file named .env in the repository root, fill in the model
settings for the agent, then run:

```bash
docker compose up --build
```

The server listens on port 5001 by default. See [../README.md](../README.md) for the settings and
[getting-started/configuration.md](getting-started/configuration.md) for configuration.

For tests, install the Python packages in `requirements.txt` and pytest, then run from the
repository root:

```bash
python3 -m pytest tests/ -q
```

Most work does not need a running agent. Frontend files, providers, canvas pages, configuration,
docs, and tests can be changed and checked without one. For a gateway that answers without an
external service, use `plugins/example-gateway/`; it echoes the message back.

## Extension points

Prefer these over editing core files.

| You want to add | Start here | Wiring |
|---|---|---|
| A gateway or agent backend | `plugins/example-gateway/` (manifest and `gateway.py`) | Subclass `GatewayBase` from `app/talk/gateways/base.py`; set `"provides": "gateway"` in the plugin manifest |
| A command line agent | `agent/clis/` (copy the shape of `agent/clis/claude.json`) | Set `AGENT_CLI`; the agent container starts it in tmux |
| A server TTS backend | `app/talk/voices/base_provider.py` | Add the class to `app/talk/voices/__init__.py` and its block to `app/talk/voices/providers_config.json` |
| A server STT backend | `app/talk/providers/stt/` | Register it in the provider registry and `app/config/providers.yaml` |
| A browser STT backend | `web/talk/WebSpeechSTT.js` as a model | Add the module under `web/talk/` and select it in the voice flow |
| A canvas page | `web/start/` (shipped pages) or a plugin page | See [extending/building-canvas-pages.md](extending/building-canvas-pages.md) |
| A face | `web/face/BaseFace.js` and `web/face/manifest.json` | See [extending/building-face-plugins.md](extending/building-face-plugins.md) |
| A server route | A routes module in the matching `app/` folder, for example `app/talk/own_words_routes.py` | Define a Flask blueprint and register it in `app/main.py` |
| A profile | `app/people/profiles/default.json` | Match `app/people/profiles/schema.json`; profiles set voice, prompt, and gateway |
| A plugin | `plugins/example-gateway/` | See [../plugins/README.md](../plugins/README.md) and [extending/plugin-system.md](extending/plugin-system.md) |

## Conventions

### Python

- Use Flask blueprints for routes.
- Use `logger = logging.getLogger(__name__)`; do not add bare `print()` calls to server code.
- Follow the existing base-class and registry pattern for providers and gateways.
- Resolve paths through `app/files/paths.py`; do not hardcode installation paths.
- Keep module docstrings and comments that explain why a decision was made.
- Add every new environment variable to `.env.example` with a short comment.

### JavaScript

- Vanilla ES modules in `web/`; no framework, bundler, or build step.
- Cross-component messages go through the event bus in `web/core/EventBus.js`.
- Adapters and the shell communicate through `web/core/EventBridge.js`.
- Release listeners, timers, sockets, and audio in the `destroy()` path.
- Match the surrounding style of the file you edit.

### General

- Keep a change focused on one feature or fix.
- Do not delete files you were not asked to touch. Deprecate with a note; see
  `app/talk/providers/llm/DEPRECATED.md` for the pattern.
- Update configuration, docs, and tests together with the code they describe.
- State what you verified and what you did not.

## Constraints

- Do not overwrite user data. Canvas pages, uploads, transcripts, music, profiles state, and the
  database belong to the person running the app.
- Keep API keys on the server. Do not send secrets to the browser.
- Treat agent output as untrusted input and use the existing sanitising and tag-handling paths.
- Confine any file-serving route to its intended directory; follow the existing safe-path helpers.
- Never let a health or readiness endpoint call a third-party API.
- Canvas manifest changes go through the existing manifest functions and lock; do not hand-edit the
  manifest.
- Plugin installs must not overwrite an existing canvas page.
- Read `docs/contributing/pr-checklist.md` and `SECURITY.md` before a security-related change.

## Done means

- [ ] `python3 -m pytest tests/ -q` passes (or you state exactly what failed).
- [ ] New environment variables are in `.env.example` with comments.
- [ ] A new provider, gateway, plugin, or adapter is registered in every place its type requires.
- [ ] No new frontend build step, framework, or bundler.
- [ ] Relevant docs are updated.
- [ ] The pull request targets `main` and contains one change.
