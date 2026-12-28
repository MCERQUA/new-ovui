# Contributing to OpenVoiceUI

Thanks for your interest in contributing. OpenVoiceUI is a voice-first front end for an AI agent:
contributions that improve voice quality, add TTS/STT providers, improve the frontend, add canvas
pages or plugins, or make setup easier are all welcome.

Please read the [Code of Conduct](CODE_OF_CONDUCT.md) before taking part.

---

## Before you start

The voice pipeline needs a gateway to an agent. The built-in agent runs in the `agent/` container
and is reached through the bundled tmux-agent gateway (`plugins/tmux-agent/`). Every other
framework is an add-on plugin with its own folder and its own page: OpenClaw
(`plugins/openclaw/`), Hermes (`plugins/hermes-agent/`), and OpenRouter
(`plugins/openrouter/`). For offline work, the `plugins/example-gateway/` echo stub needs no
external service. Without a gateway you can still work on:

- the frontend (face, settings, music player, desktop, canvas pages)
- TTS/STT provider implementations (unit-testable in isolation)
- documentation, installers and tests

Useful orientation:

- [docs/how-it-works/architecture.md](how-it-works/architecture.md): how the system is built, subsystem by subsystem
- [docs/how-it-works/vision.md](how-it-works/vision.md): positioning and explicit non-goals
- [AGENTS.md](AGENTS.md): orientation for AI coding agents working in this repo
- [docs/how-it-works/structure.md](how-it-works/structure.md): where things live and why

---

## Branch workflow

The repository is **trunk-based**. There is one long-lived branch, `main`.

- Branch off the latest `main` with a scope prefix: `feat/`, `fix/`, `refactor/`, `chore/`, `docs/`.
- Open your pull request against `main`. Nobody pushes to `main` directly, and the `test` CI check
  must pass.
- Pull requests are **squash-merged**, and the branch is deleted on merge.
- Releases are CalVer tags (`vYYYY.M.D`) cut from `main`. See [docs/contributing/releasing.md](contributing/releasing.md).

---

## Development setup

```bash
git clone https://github.com/MCERQUA/new-ovui
cd new-ovui
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env: set SECRET_KEY and the built-in agent settings (AGENT_CLI, AGENT_MODEL_URL,
# AGENT_MODEL_KEY, AGENT_MODEL). The agent itself needs the agent container: docker compose up --build
venv/bin/python3 -m app.main
```

Open `http://localhost:5001`. The admin dashboard is at `http://localhost:5001/admin`.

The full stack (app, built-in agent, supertonic voice service) runs with `docker compose up --build`
from the repository root; see [installation.md](getting-started/installation.md).

CI runs Python 3.11; the Docker image uses Python 3.12.

### Running the tests

```bash
venv/bin/pip install pytest
venv/bin/python3 -m pytest tests/ -q
```

CI runs the same files in parts at the same time (`.github/workflows/tests.yml`); the required check
`test` is green only when every part succeeded. A new test file is picked up by itself. To even out the
parts again, take the measured times from a full run: `python3 tools/ci/split_tests.py renew <run number>`.

Run the suite in a clean environment. An exported `CLERK_PUBLISHABLE_KEY` switches the app into
authenticated mode and makes the route tests fail with 401:

```bash
env -i PATH="$PATH" HOME="$HOME" venv/bin/python3 -m pytest tests/ -q
```

---

## Project structure

The short version is below; [docs/how-it-works/structure.md](how-it-works/structure.md) has the full map.

```
app/                Flask package; start with app/main.py and app/factory.py
  talk/             a voice turn: conversation route, gateways, TTS, STT providers, tools, voices
  pages/            canvas pages, versions, styles, faces, icons, themes
  people/           sign-in, identity, onboarding, profiles
  files/            paths, uploads and static files, workspace, db pool
  keys/             credential vault, key page, durable keys
  connect/          connectors and MCP
  plugins/          plugin loading, routes, registry, extensions
  safety/           access-log redaction, CSP, rate limits, public address
  admin/            admin API, service catalog, health, reports, updates
  config/           YAML/JSON configuration and loader with env overrides
web/                Vanilla JS ES modules, no build step
  core/             EventBus, EventBridge, VoiceSession, EmotionEngine
  shell/            bridges and orchestrator between adapters and UI
  talk/             browser STT/TTS and the gateway-backed adapter
  face/, ui/        faces, app shell, settings, themes
  start/, shared/   canvas pages shipped with the app and shared page modules
  admin/            admin panel page
agent/              built-in agent container: Dockerfile, bridge, CLIs, bundled skills
plugins/            optional pieces, one folder each
  tmux-agent/       bundled default gateway to the built-in agent
  openclaw/         OpenClaw gateway add-on
  hermes-agent/     Hermes gateway add-on
  openrouter/       OpenRouter/OpenAI-compatible gateway add-on
  example-gateway/  echo gateway for tests and offline development
install/            non-Docker install scripts
pinokio/            Pinokio launcher scripts
tools/              developer tools
tests/              pytest suite (tests/js holds standalone JS checks)
docs/               Documentation (the Docusaurus site builds from here)
```

---

## Adding a TTS provider

1. Copy `app/talk/voices/base_provider.py` as a starting point, in `app/talk/voices/<name>_provider.py`.
2. Implement `generate_speech(text, **kwargs) -> bytes` (raw PCM or MP3), `list_voices()`, and `get_info()`.
3. Register the class in `app/talk/voices/__init__.py` (`_PROVIDERS`) and add its metadata to `app/talk/voices/providers_config.json`.
4. Add any required env vars to `.env.example` with a comment.
5. Update the TTS provider table in `README.md`.

See [docs/how-it-works/architecture.md](how-it-works/architecture.md#how-to-add-a-new-provider) for the full recipe.

## Adding a frontend adapter

1. Copy `docs/examples/_template.js`.
2. Implement the four lifecycle methods: `init`, `start`, `stop`, `destroy`.
3. Register it in `web/shell/adapter-registry.js`.
4. Document required config keys in the adapter's comments.

## Adding a gateway plugin

Gateway plugins connect the server to any agent framework or LLM backend. Each framework is an
add-on plugin folder, not part of the core; the bundled tmux-agent is the default one.

1. Copy `plugins/example-gateway/` to `plugins/my-gateway/`.
2. Edit `plugin.json`: set your `id` and any required env vars in `requires_env`.
3. Implement `gateway.py`: subclass `GatewayBase` and implement `stream_to_queue()`.
4. Restart the server. Plugins are auto-discovered on startup.
5. Set `"gateway_id": "my-gateway"` in a profile's `adapter_config` to route traffic to it, or set `AGENT_GATEWAY`.

See [plugins/README.md](../plugins/README.md) for the event protocol and `gateway_manager.ask()`.

---

## Code style

`.editorconfig` sets the basics (UTF-8, LF, final newline, indent width per file type).

**Python**
- Follow existing patterns: Flask blueprints, `logger = logging.getLogger(__name__)`.
- No bare `print()`; use `logger.debug()` / `logger.info()`.
- Add new env vars to `.env.example` with a comment explaining them.

**JavaScript**
- Vanilla ES modules, no build step.
- Use the EventBus for cross-component communication.
- Keep adapters self-contained: no direct DOM manipulation outside `web/ui/`.
- Never persist app state in `localStorage`/`sessionStorage`; state lives on the server.

---

## Submitting a pull request

1. Fork the repo and create a branch: `git checkout -b feat/my-thing`.
2. Make your change, keeping it to one feature or fix.
3. Run the test suite.
4. Test end-to-end locally (voice in, TTS audio out, if relevant).
5. Open the PR against `main` and fill out the PR template.

Before submitting a security-related PR, read:
- [docs/how-it-works/architecture.md](how-it-works/architecture.md): how the systems connect
- [docs/contributing/pr-checklist.md](contributing/pr-checklist.md): what reviewers check
- [SECURITY.md](SECURITY.md): vulnerability reporting policy

## How pull requests are reviewed

Every PR is reviewed against the [PR review checklist](contributing/pr-checklist.md).
The maintainer will:

1. **Review the code** against the checklist (security, tag system, display pipeline, tests).
2. **Test locally** on a `devtest/pr-<number>` branch: full test suite plus a manual voice test.
3. **Merge or request changes.** If it passes, the original PR is squash-merged and you keep the
   credit. If it fails, you get specific feedback.

Security fixes get extra care because they often touch tightly coupled systems (for example, the
tag system spans several files; see the architecture doc).

---

## Reporting bugs

Use the [bug report template](../.github/ISSUE_TEMPLATE/bug_report.md). Include logs from
`journalctl -u openvoiceui -f` (systemd install), `docker compose logs -f` (Docker) or your
terminal (development). Gateway connection errors and TTS provider errors are usually the most
useful.

Security vulnerabilities go to the private channel in [SECURITY.md](SECURITY.md), never to a
public issue.

## Questions

File an [issue](https://github.com/MCERQUA/new-ovui/issues)
with the `question` label.
