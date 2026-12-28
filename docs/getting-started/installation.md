---
sidebar_position: 1
title: Installation
---

# Installation

OpenVoiceUI runs as a set of Docker containers. **[Docker](https://docs.docker.com/get-docker/) must be installed and running for all install methods.**

There are four ways to install. **Use Docker Compose for now:** the Pinokio entry and the `openvoiceui` npm package are published
from the earlier project and install that one, not this repository. Their sections describe how both will work once they are published from here.

| Method | Best For | Requirements |
|--------|----------|--------------|
| [Pinokio](#pinokio-one-click) (not published from here yet) | Trying it out, non-technical users | Pinokio app |
| [npm CLI](#npm-cli) (not published from here yet) | Standard install with interactive setup | Node.js 20+, Python 3.10+, Docker |
| [Docker Compose](#docker-compose) | Manual control, custom configuration | Docker, Docker Compose |
| [VPS / Production](#vps--production) | Public-facing deployments with SSL | Ubuntu server, Docker, nginx |

## Pinokio (One-Click)

Not published from this repository yet; today the store entry installs the earlier project.

1. Install [Pinokio](https://pinokio.co) if you don't have it
2. Search **"OpenVoiceUI"** in the Pinokio app store
3. Click **Install**, then **Start**

Pinokio handles Docker, dependencies, API key configuration, and image building automatically. Open the URL shown in Pinokio when it finishes.

## npm CLI

Not published from this repository yet; today `npx openvoiceui` fetches the earlier project. From a clone of this repository, `node install/npm/index.js setup` runs the same wizard.

The CLI provides an interactive setup wizard that walks you through configuration, builds Docker images, and manages the container lifecycle.

### Setup

```bash
npx openvoiceui setup
```

The wizard prompts for:

1. **Model for the built-in agent** -- the endpoint, key, and model name (`AGENT_MODEL_URL`, `AGENT_MODEL_KEY`, `AGENT_MODEL`) for the command line agent in `AGENT_CLI`.
2. **Groq API key** -- for Orpheus TTS. [Get a free key](https://console.groq.com). Supertonic runs locally with no key.
3. **Deepgram API key** (optional) -- for streaming STT. Falls back to browser-native Web Speech if skipped.
4. **Optional keys** -- Gemini (vision), Suno (music), and add-on gateways such as OpenClaw.
5. **Port** -- defaults to 5001.

The wizard generates a `.env` file and builds the Docker images.

### Start

```bash
npx openvoiceui start
```

This starts the `openvoiceui`, `agent`, and `supertonic` containers and injects device identity if available. Open **http://localhost:5001** and start talking.

### Other Commands

```bash
npx openvoiceui stop       # stop all containers
npx openvoiceui restart    # stop + start
npx openvoiceui status     # show container status
npx openvoiceui logs       # tail container logs (Ctrl+C to stop)
npx openvoiceui update     # pull latest source and rebuild images
npx openvoiceui config     # print the control panel URL of the installed gateway add-on (OpenClaw: http://localhost:18791)
```

## Docker Compose

For full manual control over configuration.

### 1. Clone and configure

```bash
git clone https://github.com/MCERQUA/new-ovui.git
cd new-ovui
cp .env.example .env
```

Edit `.env` with your model and secret. At minimum:

```bash
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
SECRET_KEY=any-random-string-here
```

`AGENT_MODEL_URL` is any Anthropic-compatible model service (for example Z.AI at `https://api.z.ai/api/anthropic`, model `glm-5.3-flash`). The app still starts without a model and says that no model is connected yet.

See [Configuration](/getting-started/configuration) for the full list of environment variables.

### 2. Optional: choose the agent CLI

The built-in agent runs a command line agent inside tmux. `AGENT_CLI` defaults to `claude`; for a custom command set `AGENT_CLI=custom` and `AGENT_COMMAND`. To change the Claude Code version installed in the image, set `CLAUDE_CODE_VERSION` before building.

Other agent frameworks are add-on plugins, each with its own folder and page: OpenClaw (`plugins/openclaw/`), Hermes (`plugins/hermes-agent/`), and OpenRouter (`plugins/openrouter/`). You do not need any of them for a stock install.

### 3. Build and start

```bash
docker compose up --build
```

Open **http://localhost:5001** to use the voice interface, or **http://localhost:5001/admin** for the admin dashboard.

To stop:

```bash
docker compose down
```

### Using the OpenClaw add-on

OpenClaw is a gateway add-on, not part of the stock stack. Its folder is `plugins/openclaw/`. The add-on page lists version and gateway settings in [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md), and `plugins/openclaw/compose.yml` runs its container. Install the add-on, set its settings in `.env` as described there, and select its gateway id in the profile or through `AGENT_GATEWAY`. Hermes and OpenRouter have their own pages in `plugins/hermes-agent/README.md` and `plugins/openrouter/plugin.json`.

## VPS / Production

For running on an Ubuntu server with nginx, SSL, and systemd.

### 1. Clone and configure

```bash
git clone https://github.com/MCERQUA/new-ovui.git
cd new-ovui
cp .env.example .env
```

Edit `.env`:

```bash
PORT=5001
DOMAIN=your-domain.com
SECRET_KEY=any-random-string-here
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
GROQ_API_KEY=your-groq-api-key
```

The built-in agent runs in the `agent/` container from Docker Compose. A bare VPS install of the Flask app alone needs an installed gateway add-on (or the agent container from `compose.yml`) to hold a conversation.

### 2. Create virtual environment

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### 3. Test the server

```bash
set -a && source .env && set +a
venv/bin/python3 -m app.main
```

Open `http://your-server-ip:5001` to verify, then press Ctrl+C.

### 4. Deploy with systemd and nginx

Edit the top of `install/server/setup-sudo.sh` (in the repo root) to set your domain and email, then run:

```bash
sudo bash setup-sudo.sh
```

`install/server/setup-sudo.sh` writes the nginx config itself. `install/server/setup-nginx.sh` is the nginx-only alternative
for servers where you manage SSL and systemd yourself.

This creates:
- systemd service (`install/server/openvoiceui.service`)
- nginx reverse proxy with SSL (Let's Encrypt)
- Canvas pages directory at `/var/www/openvoiceui/canvas-pages`

### 5. Verify

```bash
sudo systemctl status openvoiceui
sudo journalctl -u openvoiceui -f
```

Open `https://your-domain.com` in your browser.

<<<<<<< HEAD
See [`install/server/`](https://github.com/MCERQUA/new-ovui/tree/main/install/server) in the repository for the server setup scripts.
=======
See the [`install/`](https://github.com/MCERQUA/new-ovui/tree/main/install) directory in the repository for production install scripts.
>>>>>>> Rewrite docs for the clean app/web/agent/plugins layout

## Container Architecture

Docker Compose starts three containers that work together:

| Service | Default Port | Purpose |
|---------|-------------|---------|
| `supertonic` | Internal only (8765) | Local TTS engine, built from `plugins/voice-supertonic/container`. Free, no API key needed. Generates speech audio from text using an ONNX model. |
| `agent` | Internal 18797; published on `127.0.0.1:${AGENT_BRIDGE_HOST_PORT:-18798}` | Built-in agent container, built from `agent/`. Runs your chosen CLI (`AGENT_CLI`, default `claude`) against the provider settings in `.env`, and serves the agent bridge on port 18797. |
| `openvoiceui` | `${PORT:-5001}` on `${BIND_ADDRESS:-127.0.0.1}` | Voice UI, canvas system, admin dashboard, and all API endpoints, built from the repository root `Dockerfile`. Connects to the agent bridge at `http://agent:18797` and to Supertonic at `http://supertonic:8765`. |

The `agent` and `openvoiceui` containers share one agent workspace: the named volume `agent-workspace` is mounted at `/workspace` in the agent container and at `/app/runtime/workspace` in the `openvoiceui` container, so the agent reads and writes the same files the app sees. A shared bridge token is stored in the `agent-bridge-token` volume (read-write in the agent, read-only in the app) at `/run/agent-bridge/token`. The `openvoiceui` container waits for the `supertonic` health check before starting. Add-on gateway containers, such as OpenClaw, join the same stack through their own compose file.

Data is stored in Docker named volumes:
- `agent-workspace` -- shared work folder mounted at `/workspace` in the agent container and `/app/runtime/workspace` in `openvoiceui`: agent files, knowledge, projects
- `agent-state` -- agent bridge state (`/var/lib/agent-bridge`)
- `agent-bridge-token` -- shared token for the app-to-agent bridge (`/run/agent-bridge/token`)
- `openvoiceui-runtime` -- the app's runtime directory (`/app/runtime`)
- `canvas-pages`, `uploads`, `transcripts`, `generated-music`, `music` -- mounted into both containers so the agent and the app see the same canvas pages, uploads, transcripts and music

## CLI Reference

All commands are available via `npx openvoiceui <command>` or, if installed globally, `openvoiceui <command>`.

| Command | Description |
|---------|-------------|
| `setup` | Interactive wizard. Configures model and API keys, generates `.env`, builds Docker images. |
| `start` | Start all containers (`docker compose up -d`). Injects device identity. |
| `stop` | Stop all containers (`docker compose down`). |
| `restart` | Stop and start all containers. |
| `status` | Show container status (`docker compose ps`). |
| `logs` | Stream container logs in real time. Ctrl+C to stop. |
| `update` | Pull latest source (if git clone) and rebuild Docker images. Restarts containers if they were running. |
| `config` | Print the control panel URL of the installed gateway add-on (OpenClaw: `http://localhost:18791`). |

## Upgrading from Pre-2.0

If you have an existing installation, runtime data directories moved under `runtime/`:

| Old Location | New Location |
|---|---|
| `uploads/` | `runtime/uploads/` |
| `canvas-pages/` | `runtime/canvas-pages/` |
| `known_faces/` | `runtime/known_faces/` |
| `music/` | `runtime/music/` |
| `generated_music/` | `runtime/generated_music/` |
| `faces/` | `runtime/faces/` |
| `transcripts/` | `runtime/transcripts/` |
| `usage.db` | `runtime/usage.db` |

To migrate:

```bash
mkdir -p runtime
for dir in uploads canvas-pages known_faces music generated_music faces transcripts; do
  [ -d "$dir" ] && mv "$dir" "runtime/$dir"
done
[ -f usage.db ] && mv usage.db runtime/usage.db
```

Docker users: `docker compose down`, pull the latest code, then `docker compose up --build`. Volume mounts already point to `runtime/`.

## Next Steps

- [Configuration](/getting-started/configuration) -- environment variables and API keys
- [OpenClaw Requirements](../../plugins/openclaw/REQUIREMENTS.md) -- the OpenClaw add-on's version and settings
- [The agent in tmux](../how-it-works/agent-in-tmux.md) -- how the built-in agent container works
- [Admin Dashboard](/features/admin-dashboard) -- manage profiles, providers, and plugins from the browser
