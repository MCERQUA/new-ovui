<p align="center">
  <img src="docs/banner.jpg" alt="OpenVoiceUI" width="100%" />
</p>

# OpenVoiceUI

**A voice-first screen for your own AI agent.** You talk to it in the browser. It answers out loud and puts working
pages on the screen while it talks: dashboards, tools, reports, small apps.

It runs on your own machine, with your own keys and your own files. MIT licensed.

## Start

You need Docker with Compose. Configure the agent in `.env` before the build command below.

```bash
git clone https://github.com/MCERQUA/new-ovui.git openvoiceui
cd openvoiceui
cp .env.example .env
docker compose up --build
```

For now, Docker Compose is the way to install this repository. The Pinokio store entry and the published
`openvoiceui` npm package both install the earlier project. The files under `pinokio/` and `install/npm/` work from
a clone; for npm run `node install/npm/index.js setup`.

For the default Claude Code setup, set the model in `.env`:

```
AGENT_CLI=claude
AGENT_MODEL_URL=...     # address of an Anthropic-compatible model service, for example Z.AI
AGENT_MODEL_KEY=...     # your key there
AGENT_MODEL=...         # the model's name
```

Alternatively, set `AGENT_CLI=codex`, leave the provider URL and key blank, and clear any previous model
name to use the Codex default. Rebuild after switching. In another terminal, open a shell inside the
agent container, run `tmux attach -t agent` and sign in yourself. Review any workspace and command
approvals there. Detach with Ctrl+B then D.

Codex 0.179.0 was tested with recorded terminal screens and a simulated streaming reply. A signed-in
Docker voice turn remains unverified.

Then open **http://localhost:5001**, allow the microphone and talk.

The app opens on this machine only. To reach it from other machines, set up a sign-in first (Clerk keys,
`CANVAS_REQUIRE_AUTH=true` and `ALLOWED_USER_IDS` in `.env`), then set `BIND_ADDRESS=0.0.0.0`: a fresh install has no
sign-in, and anyone who can reach the port could use it.

| Container | What it does |
|---|---|
| `openvoiceui` | the screen, the pages, the settings (port 5001) |
| `agent` | your agent, a command line program in a tmux session |
| `supertonic` | a free voice that runs locally |

## How it works

```
browser ── voice ──► openvoiceui ── one turn ──► agent container (tmux)
   ▲                     │                             │
   └── speech, pages ────┴◄──────── what it says ──────┘
```

- **The agent is yours to choose.** The image installs Claude Code or Codex. A custom command requires its own
  executable and matching terminal patterns. Agent frameworks such as [OpenClaw](plugins/openclaw/) and [Hermes](plugins/hermes-agent/)
  are add-ons.
- **Nothing is put in the agent's mouth.** If the agent is down or late, the screen says so. No canned sentence is spoken.
- **Your files stay with you**, in a folder on your machine or in a storage bucket of your own.

More: [the agent in tmux](docs/how-it-works/agent-in-tmux.md) · [storage](docs/how-it-works/storage.md) · [the agent's workspace](docs/how-it-works/workspace.md)

## A small core, and plugins

The core is talking, pages, sign-in, keys and files. Everything else lives in [`plugins/`](plugins/), one folder each.
Hermes and the
animated characters are entries for the [plugin catalog](https://github.com/MCERQUA/openvoiceui-plugins); their code comes from there when you install them.

| For | Plugins |
|---|---|
| Business | business hub, booking, Twenty CRM, SEO, websites, social |
| Making things | images, music, stories, 3D, camera and job albums, teleprompter |
| Watching the system | JamFlow board, with helpers that sleep until you switch them on |
| Agents | tmux agent (default), OpenClaw, Hermes, OpenRouter |
| Voices | ElevenLabs, Hume, xAI, Supertonic |

Build your own: [plugins](plugins/README.md) · [a helper for the board](plugins/jamflow/MAKE-A-HELPER.md) ·
[a page](docs/extending/building-canvas-pages.md) · [a face](docs/extending/building-face-plugins.md)

## Where things are

```
app/        the server
web/        the screen
agent/      the agent container
plugins/    everything optional
install/    other ways to install from a clone (npm CLI, a bare server)
pinokio/    the Pinokio entry that runs from this folder
docs/  tests/  tools/
```

[How the application is put together](docs/how-it-works/structure.md) names the job of every folder and the rules a test checks.

## Work on it

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt pytest
venv/bin/python3 -m pytest tests/ -q
```

The screen has no build step: edit a file in `web/` and reload. Read [CONTRIBUTING](docs/CONTRIBUTING.md) before the first pull
request, and [SECURITY](docs/SECURITY.md) to report a problem in private.

[All documents](docs/README.md) · [Changelog](docs/CHANGELOG.md) · [License](LICENSE)
