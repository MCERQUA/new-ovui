---
sidebar_position: 1
title: Development Setup
---

# Development Setup

This guide covers how to set up OpenVoiceUI for local development and submit contributions.

## Before You Start

The voice pipeline needs a gateway to an agent. The built-in agent runs in the `agent/` container, reached by the bundled tmux-agent gateway (`plugins/tmux-agent/`). Every other framework is an add-on plugin folder with its own page: OpenClaw (`plugins/openclaw/`), Hermes (`plugins/hermes-agent/`), and OpenRouter (`plugins/openrouter/`). For offline development, `plugins/example-gateway/` is an echo stub that needs no external service. If you don't have a gateway, you can still contribute to:

- Frontend UI (the face, settings panel, music player)
- TTS provider implementations (unit-testable in isolation)
- Documentation, setup scripts, tests
- Canvas system (HTML page display layer)

## Local Setup

```bash
git clone https://github.com/MCERQUA/new-ovui
cd new-ovui
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env: set SECRET_KEY and the built-in agent settings (AGENT_CLI, AGENT_MODEL_URL,
# AGENT_MODEL_KEY, AGENT_MODEL). The agent itself runs in the agent container.
venv/bin/python3 -m app.main
```

Open `http://localhost:5001` in your browser. To run the app together with the agent and the supertonic voice service, use `docker compose up --build` from the repository root; see [installation.md](../getting-started/installation.md).

## Branch Workflow

The repository is **trunk-based**: there is a single long-lived branch, `main`.

- Branch off the latest `main` (`feat/...`, `fix/...`, `docs/...`, `chore/...`).
- Open your PR against `main`. Nobody pushes to `main` directly; the `test` CI check must pass.
- PRs are **squash-merged** and the branch is deleted on merge.
- Releases are CalVer tags (`vYYYY.M.D`) cut from `main` -- see `docs/contributing/releasing.md`.

## Project Structure

```
app/                Flask package; start with app/main.py and app/factory.py
  talk/             a voice turn: conversation route, gateways, TTS, STT providers, tools, voices
  talk/gateways/    GatewayBase and compatibility helpers
  talk/voices/      live TTS provider implementations and catalog
  pages/            canvas pages, versions, styles, faces, icons, themes
  people/           sign-in, identity, onboarding, profiles
  files/            paths, uploads and static files, workspace, db pool
  keys/             credential vault, key page, durable keys
  connect/          connectors and MCP
  plugins/          plugin loading, routes, registry, extensions
  safety/           access-log redaction, CSP, rate limits, public address
  admin/            admin API, service catalog, health, reports, updates
  config/           YAML/JSON configuration and loader
web/                Vanilla JS ES modules (no build step)
  core/             EventBus, EventBridge, VoiceSession, EmotionEngine
  shell/            bridges and orchestrator between adapters and UI
  talk/             browser STT/TTS and the gateway-backed adapter
  face/, ui/        faces, app shell, settings, themes
  start/, shared/   shipped canvas pages and shared page modules
agent/              built-in agent container: Dockerfile, bridge, CLIs, skills
plugins/            optional pieces, one folder each
  tmux-agent/       bundled default gateway to the built-in agent
  openclaw/         OpenClaw gateway add-on
  hermes-agent/     Hermes gateway add-on
  openrouter/       OpenRouter/OpenAI-compatible gateway add-on
  example-gateway/  reference echo gateway
  README.md         plugin authoring guide
```

## Adding a TTS Provider

1. Copy `app/talk/voices/base_provider.py` as a starting point, in `app/talk/voices/<name>_provider.py`
2. Implement `generate_speech(text, **kwargs) -> bytes` (returns raw PCM or MP3), `list_voices()`, and `get_info()`
3. Register the class in `app/talk/voices/__init__.py` (`_PROVIDERS`) and add its metadata to `app/talk/voices/providers_config.json`
4. Add any required env vars to `.env.example`
5. Update the TTS provider table in `README.md`

## Adding a Frontend Adapter

1. Copy `docs/examples/_template.js`
2. Implement the four lifecycle methods: `init`, `start`, `stop`, `destroy`
3. Register it in `web/shell/adapter-registry.js`
4. Document required config keys in your adapter's comments

## Adding a Gateway Plugin

Gateway plugins connect the server to any agent framework or LLM backend (LangChain, AutoGen, direct API calls, etc.). Each framework is an add-on folder; the bundled tmux-agent is the default one.

1. Copy `plugins/example-gateway/` to `plugins/my-gateway/`
2. Edit `plugin.json` -- set your `id` and any required env vars in `requires_env`
3. Implement `gateway.py` -- subclass `GatewayBase`, implement `stream_to_queue()`
4. Restart the server -- it auto-discovers plugins on startup
5. Set `"gateway_id": "my-gateway"` in a profile's `adapter_config` to route traffic to it, or set `AGENT_GATEWAY`

See [`plugins/README.md`](https://github.com/MCERQUA/new-ovui/blob/main/plugins/README.md) for the full event protocol and `gateway_manager.ask()` for inter-gateway calls.

## Code Style

### Python

- Follow existing patterns -- Flask blueprints, logging via `logger = logging.getLogger(__name__)`
- No bare `print()` statements -- use `logger.debug()` / `logger.info()`
- Add new env vars to `.env.example` with a comment explaining them

### JavaScript

- Vanilla ES modules, no build step required
- Follow the EventBus pattern for cross-component communication
- Keep adapters self-contained -- no direct DOM manipulation outside `web/ui/`

## Submitting a PR

1. Fork the repo and create a branch: `git checkout -b feature/my-thing`
2. Make your changes
3. Run the test suite: `venv/bin/python3 -m pytest tests/ -q`
4. Test end-to-end locally (voice in, TTS audio out if relevant)
5. Submit a PR targeting `main` -- fill out the PR template
6. Keep PRs focused -- one feature or fix per PR

**Before submitting security-related PRs**, read:
- [Architecture](https://github.com/MCERQUA/new-ovui/blob/main/docs/how-it-works/architecture.md) -- understand how systems connect
- [PR Review Checklist](pr-checklist.md) -- what reviewers check
- [Security](/contributing/security) -- vulnerability reporting policy

## How PRs Are Reviewed

Every PR is reviewed against the [PR Review Checklist](pr-checklist.md). The maintainer will:

1. **Code review** -- check the PR against the review checklist (security, tag system, display pipeline, tests)
2. **Test locally** -- create a `devtest/pr-<number>` branch, apply changes, run full test suite + manual voice test
3. **Merge or request changes** -- if tests pass, the original PR is merged (you keep full commit credit). If tests fail, specific feedback is provided.

This process ensures that every change is verified in context before it reaches `main`. Security fixes in particular are tested carefully because they often touch systems that are tightly coupled (e.g., the tag system spans 4 files -- see the Architecture doc).

## Reporting Bugs

Use the [bug report template](https://github.com/MCERQUA/new-ovui/blob/main/.github/ISSUE_TEMPLATE/bug_report.md).

Include logs from `journalctl -u openvoiceui -f` (production) or your terminal (development). The most useful logs are usually gateway connection errors or TTS provider errors.

## Questions

File an [issue](https://github.com/MCERQUA/new-ovui/issues) with the `question` label.
